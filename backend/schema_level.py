"""
schema_level.py
===============

Schema-to-schema inventory and per-table schema health comparison.

Compares two HANA schemas by table name:

* Tables present only in source or only in target
* For name-matched tables: column metadata + PK compare via
  :func:`schema_compare.compare_schema`, summarised as pass/fail counts

Full per-column diff lists are intentionally omitted from the inventory
response (size); the UI drills into a matching pair with the existing
table-level ``/api/validate`` flow.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from hdbcli import dbapi

from metadata import MetadataError, list_tables
from metadata_cache import get_table_snapshot
from schema_compare import ComparisonReport, compare_schema, is_schema_identical
from validation.sql_identifiers import _qualified_name

logger = logging.getLogger(__name__)

_DIFF_LIST_KEYS = (
    "missing_columns",
    "extra_columns",
    "datatype_difference",
    "length_difference",
    "precision_difference",
    "scale_difference",
    "nullable_difference",
    "default_difference",
    "column_order_difference",
)


def _difference_summary(report: ComparisonReport) -> Dict[str, Any]:
    """Compact category counts from a table-pair schema report."""
    summary: Dict[str, Any] = {
        key: len(report.get(key) or []) for key in _DIFF_LIST_KEYS
    }
    summary["primary_key_difference"] = bool(report.get("primary_key_difference"))
    return summary


def _difference_count(summary: Dict[str, Any]) -> int:
    total = sum(int(summary.get(key) or 0) for key in _DIFF_LIST_KEYS)
    if summary.get("primary_key_difference"):
        total += 1
    return total


def _get_row_count(
    connection: dbapi.Connection,
    schema_name: str,
    table_name: str,
) -> Optional[int]:
    """Return row count for a table, or ``None`` if the query fails."""
    qualified = _qualified_name(schema_name, table_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM {qualified}")
            row = cursor.fetchone()
    except dbapi.Error as exc:
        logger.warning("Row count unavailable for %s: %s", qualified, exc)
        return None
    if not row or row[0] is None:
        return None
    return int(row[0])


def _table_stats(
    connection: dbapi.Connection,
    schema_name: str,
    table_name: str,
) -> Tuple[int, Optional[int]]:
    """Return ``(column_count, row_count)`` for a single table."""
    metadata, _ = get_table_snapshot(connection, schema_name, table_name)
    row_count = _get_row_count(connection, schema_name, table_name)
    return len(metadata), row_count


def _presence_row(
    table_name: str,
    column_count: int,
    row_count: Optional[int],
) -> Dict[str, Any]:
    return {
        "table": table_name,
        "column_count": column_count,
        "row_count": row_count,
    }


def compare_schemas(
    connection: dbapi.Connection,
    source_schema: str,
    target_schema: str,
) -> Dict[str, Any]:
    """Compare two schemas: table inventory + matched-table schema health.

    Args:
        connection: Open HANA connection.
        source_schema: Reference schema name.
        target_schema: Schema under test.

    Returns:
        JSON-serialisable inventory report with ``summary``, presence lists,
        and ``matched_tables`` rows (status + difference counts).
    """
    source_schema = source_schema.strip()
    target_schema = target_schema.strip()

    logger.info("Comparing schemas %s ↔ %s", source_schema, target_schema)

    source_tables = set(list_tables(connection, source_schema))
    target_tables = set(list_tables(connection, target_schema))

    only_in_source_names = sorted(source_tables - target_tables)
    only_in_target_names = sorted(target_tables - source_tables)
    matched_names = sorted(source_tables & target_tables)

    only_in_source: List[Dict[str, Any]] = []
    for table_name in only_in_source_names:
        try:
            column_count, row_count = _table_stats(connection, source_schema, table_name)
        except MetadataError as exc:
            logger.warning(
                "Skipping stats for %s.%s: %s", source_schema, table_name, exc
            )
            only_in_source.append(_presence_row(table_name, 0, None))
            continue
        only_in_source.append(_presence_row(table_name, column_count, row_count))

    only_in_target: List[Dict[str, Any]] = []
    for table_name in only_in_target_names:
        try:
            column_count, row_count = _table_stats(connection, target_schema, table_name)
        except MetadataError as exc:
            logger.warning(
                "Skipping stats for %s.%s: %s", target_schema, table_name, exc
            )
            only_in_target.append(_presence_row(table_name, 0, None))
            continue
        only_in_target.append(_presence_row(table_name, column_count, row_count))

    matched_tables: List[Dict[str, Any]] = []
    pass_count = 0
    fail_count = 0

    for table_name in matched_names:
        source_meta, source_pk = get_table_snapshot(
            connection, source_schema, table_name
        )
        target_meta, target_pk = get_table_snapshot(
            connection, target_schema, table_name
        )
        report = compare_schema(source_meta, target_meta, source_pk, target_pk)
        diff_summary = _difference_summary(report)
        identical = is_schema_identical(report)
        status = "pass" if identical else "fail"
        source_row_count = _get_row_count(connection, source_schema, table_name)
        target_row_count = _get_row_count(connection, target_schema, table_name)
        if identical:
            pass_count += 1
        else:
            fail_count += 1

        matched_tables.append(
            {
                "table": table_name,
                "status": status,
                "source_column_count": len(source_meta),
                "target_column_count": len(target_meta),
                "source_row_count": source_row_count,
                "target_row_count": target_row_count,
                "source_primary_keys": list(source_pk),
                "target_primary_keys": list(target_pk),
                "difference_count": _difference_count(diff_summary),
                "difference_summary": diff_summary,
            }
        )

    inventory_gap = bool(only_in_source or only_in_target)
    overall_status = "pass" if not inventory_gap and fail_count == 0 else "fail"

    result: Dict[str, Any] = {
        "source_schema": source_schema,
        "target_schema": target_schema,
        "summary": {
            "source_table_count": len(source_tables),
            "target_table_count": len(target_tables),
            "only_in_source_count": len(only_in_source),
            "only_in_target_count": len(only_in_target),
            "matched_count": len(matched_names),
            "matched_pass_count": pass_count,
            "matched_fail_count": fail_count,
            "overall_status": overall_status,
        },
        "only_in_source": only_in_source,
        "only_in_target": only_in_target,
        "matched_tables": matched_tables,
    }

    logger.info(
        "Schema compare %s ↔ %s: %d matched (%d pass / %d fail), "
        "%d only source, %d only target → %s",
        source_schema,
        target_schema,
        len(matched_names),
        pass_count,
        fail_count,
        len(only_in_source),
        len(only_in_target),
        overall_status,
    )
    return result
