"""
validation_runner.py
====================

Shared validation orchestration used by both the CLI (``main.py``) and the
web API (``api.py``). Keeps connection, metadata, schema compare, table-level
validation, and optional LLM summary on one code path.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from config import (
    AppConfig,
    ConfigError,
    OpenAIConfig,
    TableRef,
    TableValidationConfig,
    load_hana_config,
    load_openai_config,
    load_table_validation_config,
)
from hana_connection import (
    HanaConnectionError,
    close_connection,
    connect_from_config,
)
from llm_summary import LLMSummaryError, TokenUsage, get_llm_summary
from metadata import MetadataError, get_primary_keys, get_table_metadata
from schema_compare import compare_schema
from validation import TableValidationError, build_table_validation_report
from timing import timed

logger = logging.getLogger(__name__)


class ValidationRunError(Exception):
    """Raised when a validation run fails with a user-facing message."""

    def __init__(self, message: str, *, code: str = "validation_error") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ValidationOverrides:
    """UI / API overrides for table names and validation options."""

    source_schema: str
    source_table: str
    target_schema: str
    target_table: str
    key_columns: Optional[str] = None
    date_column: Optional[str] = None
    load_timestamp_column: Optional[str] = None
    enable_checksum: Optional[bool] = None
    checksum_max_rows: Optional[int] = None
    openai_model: Optional[str] = None
    run_ai_summary: bool = True


def get_form_defaults() -> Dict[str, Any]:
    """Return form pre-fill values from the environment (no secrets).

    ``key_columns``/``date_column`` are intentionally NOT defaulted from
    ``.env`` here — those env defaults exist for the CLI (a fixed table
    pair), but the UI compares an arbitrary table pair each run, so a
    hardcoded column name (e.g. one specific to a single table) would break
    every other table. The UI's own per-pair auto-suggestion (based on live
    catalog metadata) is the only source of defaults for the web form.
    """
    tv = load_table_validation_config()
    return {
        # Source/target are selected in the frontend UI, not persisted in .env.
        "source_schema": "",
        "source_table": "",
        "target_schema": "",
        "target_table": "",
        "key_columns": "",
        "date_column": "",
        "load_timestamp_column": tv.load_timestamp_column or "",
        "enable_checksum": tv.enable_checksum,
        "checksum_max_rows": tv.checksum_max_rows,
        "openai_model": (os.getenv("OPENAI_MODEL") or "gpt-5").strip() or "gpt-5",
        "run_ai_summary": True,
        "hana_configured": bool(
            (os.getenv("HANA_HOST") or "").strip()
            and (os.getenv("HANA_USER") or "").strip()
            and (os.getenv("HANA_PASSWORD") or "").strip()
        ),
        "openai_configured": bool((os.getenv("OPENAI_API_KEY") or "").strip()),
    }


def build_config_from_overrides(overrides: ValidationOverrides) -> AppConfig:
    """Build :class:`AppConfig` from ``.env`` connection settings + UI overrides.

    HANA (and optionally OpenAI) credentials stay in the environment. Table
    names and validation options come from ``overrides``.

    Raises:
        ConfigError: If required HANA (or OpenAI, when AI is on) settings are missing.
        ValidationRunError: If required table fields are empty.
    """
    source_schema = overrides.source_schema.strip()
    source_table = overrides.source_table.strip()
    target_schema = overrides.target_schema.strip()
    target_table = overrides.target_table.strip()

    if not source_schema or not source_table:
        raise ValidationRunError(
            "Source schema and table are required.", code="config"
        )
    if not target_schema or not target_table:
        raise ValidationRunError(
            "Target schema and table are required.", code="config"
        )

    # NOTE: key_columns/date_column intentionally do NOT fall back to the
    # .env-based CLI defaults here — those are for a single fixed CLI table
    # pair, and would silently break every other table pair the UI compares
    # (see get_form_defaults). An empty override means "let table_validation's
    # own per-table inference (primary key / first date column) decide."
    base_tv = load_table_validation_config()
    key_columns = overrides.key_columns.strip() if overrides.key_columns else None
    date_column = overrides.date_column.strip() if overrides.date_column else None
    load_ts = (
        overrides.load_timestamp_column.strip()
        if overrides.load_timestamp_column and overrides.load_timestamp_column.strip()
        else None
    )

    table_validation = TableValidationConfig(
        key_columns=key_columns,
        date_column=date_column,
        load_timestamp_column=load_ts,
        enable_checksum=(
            base_tv.enable_checksum
            if overrides.enable_checksum is None
            else overrides.enable_checksum
        ),
        checksum_max_rows=(
            base_tv.checksum_max_rows
            if overrides.checksum_max_rows is None
            else overrides.checksum_max_rows
        ),
    )

    if overrides.run_ai_summary:
        openai = load_openai_config()
        if overrides.openai_model and overrides.openai_model.strip():
            openai = OpenAIConfig(
                api_key=openai.api_key,
                model=overrides.openai_model.strip(),
            )
    else:
        # Placeholder — LLM is not called when run_ai_summary is False.
        openai = OpenAIConfig(api_key="", model="gpt-5")

    return AppConfig(
        hana=load_hana_config(),
        source=TableRef(schema=source_schema, table=source_table),
        target=TableRef(schema=target_schema, table=target_table),
        openai=openai,
        table_validation=table_validation,
        report_output_path=(os.getenv("REPORT_OUTPUT_PATH") or None),
    )


def run_validation(
    config: AppConfig,
    *,
    run_ai_summary: bool = True,
) -> Dict[str, Any]:
    """Run schema + table-level validation (and optional AI summary).

    Args:
        config: Fully resolved application configuration.
        run_ai_summary: When False, skip the OpenAI call.

    Returns:
        Structured result::

            {
              "schema_comparison": ...,
              "table_level_validation": ...,
              "ai_summary": str | null,
              "token_usage": {
                  "prompt_tokens", "completion_tokens", "total_tokens"
              } | null,
              "source": {"schema", "table"},
              "target": {"schema", "table"},
              "run_timestamp": ISO-8601 UTC string,
              "overall_status": "pass" | "warn" | "fail",
              "timings": {step_name: seconds, ..., "total": seconds},
            }

    Raises:
        ValidationRunError: On config, connection, metadata, or table validation failure.
    """
    connection = None
    timings: Dict[str, float] = {}
    run_start = time.perf_counter()
    try:
        with timed(timings, "hana_connect"):
            connection = connect_from_config(config.hana)

        with timed(timings, "source_metadata"):
            source_metadata = get_table_metadata(
                connection, config.source.schema, config.source.table
            )
        with timed(timings, "source_primary_keys"):
            source_pk = get_primary_keys(
                connection, config.source.schema, config.source.table
            )
        with timed(timings, "target_metadata"):
            target_metadata = get_table_metadata(
                connection, config.target.schema, config.target.table
            )
        with timed(timings, "target_primary_keys"):
            target_pk = get_primary_keys(
                connection, config.target.schema, config.target.table
            )

        with timed(timings, "schema_comparison"):
            schema_comparison = compare_schema(
                source_metadata, target_metadata, source_pk, target_pk
            )
        table_level_validation = build_table_validation_report(
            connection,
            config.source,
            config.target,
            source_metadata,
            target_metadata,
            source_pk,
            target_pk,
            config.table_validation,
            timings=timings,
        )

        comparison_report: Dict[str, Any] = {
            "schema_comparison": schema_comparison,
            "table_level_validation": table_level_validation,
        }

        ai_summary: Optional[str] = None
        token_usage: Optional[Dict[str, int]] = None
        if run_ai_summary:
            with timed(timings, "ai_summary"):
                try:
                    summary_text, usage = get_llm_summary(
                        comparison_report, config.openai
                    )
                    ai_summary = summary_text
                    if isinstance(usage, TokenUsage):
                        token_usage = usage.as_dict()
                except LLMSummaryError as exc:
                    logger.error("AI summary unavailable: %s", exc)
                    ai_summary = f"(AI summary unavailable: {exc})"

        overall_status = _derive_overall_status(
            schema_comparison, table_level_validation
        )

        timings["total"] = round(time.perf_counter() - run_start, 3)
        logger.info("Validation timing breakdown (seconds): %s", timings)

        return {
            "schema_comparison": schema_comparison,
            "table_level_validation": table_level_validation,
            "ai_summary": ai_summary,
            "token_usage": token_usage,
            "source": {
                "schema": config.source.schema,
                "table": config.source.table,
                "primary_keys": source_pk,
            },
            "target": {
                "schema": config.target.schema,
                "table": config.target.table,
                "primary_keys": target_pk,
            },
            "run_timestamp": datetime.now(timezone.utc).isoformat(),
            "overall_status": overall_status,
            "timings": timings,
        }

    except HanaConnectionError as exc:
        raise ValidationRunError(str(exc), code="connection") from exc
    except MetadataError as exc:
        raise ValidationRunError(str(exc), code="metadata") from exc
    except TableValidationError as exc:
        raise ValidationRunError(str(exc), code="table_validation") from exc
    except ConfigError as exc:
        raise ValidationRunError(str(exc), code="config") from exc
    finally:
        close_connection(connection)


def _derive_overall_status(
    schema_comparison: Dict[str, Any],
    table_level_validation: Dict[str, Any],
) -> str:
    """Derive a coarse pass / warn / fail status from both layers."""
    schema_issues = any(
        [
            schema_comparison.get("missing_columns"),
            schema_comparison.get("extra_columns"),
            schema_comparison.get("datatype_difference"),
            schema_comparison.get("length_difference"),
            schema_comparison.get("precision_difference"),
            schema_comparison.get("scale_difference"),
            schema_comparison.get("nullable_difference"),
            schema_comparison.get("default_difference"),
            schema_comparison.get("column_order_difference"),
            schema_comparison.get("primary_key_difference"),
        ]
    )

    metrics = table_level_validation.get("metrics_report_table") or []
    mismatches = [row for row in metrics if row.get("match") is False]
    hard_fails = {
        "row_count",
        "duplicate_count",
        "deleted_rows",
        "inserted_rows",
        "checksum_sha256",
    }
    has_hard_fail = any(row.get("metric_key") in hard_fails for row in mismatches)

    column_rows = (
        table_level_validation.get("column_level_validation", {}).get("report_rows") or []
    )
    column_mismatches = [row for row in column_rows if row.get("match") is False]

    if schema_issues or has_hard_fail:
        return "fail"
    if mismatches or column_mismatches:
        return "warn"
    return "pass"
