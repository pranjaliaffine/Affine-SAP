"""
api.py
======

Thin FastAPI web layer for the SAP HANA Table Validation tool.

Endpoints
---------
GET  /api/health          Liveness check.
GET  /api/defaults        Form pre-fill from ``.env`` (no secrets).
GET  /api/schemas         List schemas visible in HANA.
GET  /api/tables          List tables for a schema (``?schema=...``).
POST /api/validate         Table-pair Layer 1 (column metadata) + run setup.
                            Layers 2/3 are separate, on-demand calls below.
POST /api/validate/schemas Schema-to-schema inventory + matched-table
                            schema health (pass/fail counts per table).
POST /api/validate/table   Layer 2 only (row counts, keys, dates, checksum).
POST /api/validate/column  Layer 3 only (numeric/string/date/boolean column
                            profiling).
POST /api/layer-actions    Per-row remediation actions for whichever rows
                            are currently visible in a layer's table.
POST /api/ai-summary       Generate the holistic AI summary on demand from
                           already-computed layer results (Observations +
                           Overall Summary only — no actions; those come
                           from /api/layer-actions instead).

Also serves the built React frontend from ``frontend/dist`` when present.

Start (API + built UI)::

    uvicorn api:app --reload --port 8000

During frontend development, run Vite separately (proxies ``/api`` to this
server) — see README.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import ConfigError, OpenAIConfig, TableRef, TableValidationConfig, load_hana_config, load_openai_config
from hana_connection import HanaConnectionError, close_connection, connect_from_config
from llm_summary import (
    LLMSummaryError,
    TokenUsage,
    estimate_cost_usd,
    get_llm_summary,
    get_row_actions,
)
from metadata import MetadataError, list_schemas, list_tables
from metadata_cache import get_table_snapshot
from schema_compare import compare_schema
from schema_level import compare_schemas
from validation import (
    TableValidationError,
    build_column_level_report,
    build_table_level_report,
    suggest_validation_columns,
)
from timing import timed
from validation_runner import get_form_defaults


def _json_safe(value: Any) -> Any:
    """Round-trip through JSON so HANA datetimes/decimals serialize cleanly."""
    return json.loads(json.dumps(value, default=str))


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("api")


def _catalog_error(exc: Exception) -> HTTPException:
    """Map a caught exception to an HTTPException with a stable ``code`` the
    frontend can branch on, instead of a generic 500 for every failure mode."""
    if isinstance(exc, ConfigError):
        return HTTPException(
            status_code=400, detail={"code": "config", "message": str(exc)}
        )
    if isinstance(exc, HanaConnectionError):
        return HTTPException(
            status_code=400, detail={"code": "connection", "message": str(exc)}
        )
    if isinstance(exc, MetadataError):
        return HTTPException(
            status_code=400, detail={"code": "metadata", "message": str(exc)}
        )
    if isinstance(exc, TableValidationError):
        return HTTPException(
            status_code=400, detail={"code": "table_validation", "message": str(exc)}
        )
    logger.exception("Unexpected catalog error")
    return HTTPException(
        status_code=500, detail={"code": "internal", "message": str(exc)}
    )


app = FastAPI(title="SAP HANA Table Validation", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:8001",
        "http://127.0.0.1:8001",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_request_timing(request: Request, call_next):
    """Log total wall-clock time per request, so lazy-load endpoints
    (schemas/tables/column-suggestions) are visible alongside /api/validate
    in the timing breakdown, without instrumenting each handler by hand."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = round(time.perf_counter() - start, 3)
    logger.info("%s %s -> %ss", request.method, request.url.path, elapsed)
    response.headers["X-Response-Time"] = str(elapsed)
    return response


class TableRefRequest(BaseModel):
    """Common source/target table identification shared by every layer call."""

    source_schema: str = Field(..., min_length=1)
    source_table: str = Field(..., min_length=1)
    target_schema: str = Field(..., min_length=1)
    target_table: str = Field(..., min_length=1)


class SchemaPairRequest(BaseModel):
    """Source/target schema pair for whole-schema inventory comparison."""

    source_schema: str = Field(..., min_length=1)
    target_schema: str = Field(..., min_length=1)


class TableLevelRequest(TableRefRequest):
    """Layer 2 payload — adds the validation options only that layer needs."""

    key_columns: Optional[str] = None
    date_column: Optional[str] = None
    load_timestamp_column: Optional[str] = None
    enable_checksum: bool = False
    checksum_max_rows: int = Field(default=500_000, ge=1)


class ColumnLevelRequest(TableRefRequest):
    """Layer 3 payload — adds the string character-class metrics toggle.

    Those 6 metrics are LIKE_REGEXPR-based and measured as the dominant cost
    of Layer 3 on wide/large tables (30-90s+ vs <1s for everything else) —
    opt-in via the UI checkbox rather than always computed.
    """

    include_string_char_metrics: bool = False


class AiSummaryRequest(BaseModel):
    """Payload for an on-demand AI summary over an already-computed comparison."""

    schema_comparison: Dict[str, Any]
    table_level_validation: Dict[str, Any]
    openai_model: Optional[str] = None


class LayerActionsRequest(BaseModel):
    """Payload for on-demand per-row actions over whichever rows are
    currently visible in a layer's table (kept small by the UI itself)."""

    layer: str = Field(..., min_length=1)
    rows: List[Dict[str, Any]]
    openai_model: Optional[str] = None


@app.get("/api/health")
def health() -> Dict[str, str]:
    """Simple liveness probe."""
    return {"status": "ok"}


@app.get("/api/defaults")
def defaults() -> Dict[str, Any]:
    """Return non-secret form defaults from the environment."""
    return get_form_defaults()


@app.get("/api/schemas")
def schemas() -> Dict[str, List[str]]:
    """List schemas that contain tables (for UI dropdowns)."""
    connection = None
    try:
        connection = connect_from_config(load_hana_config())
        return {"schemas": list_schemas(connection)}
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.get("/api/tables")
def tables(
    schema: str = Query(..., min_length=1, description="Schema name"),
) -> Dict[str, Any]:
    """List tables in a schema (for UI dropdowns)."""
    connection = None
    try:
        connection = connect_from_config(load_hana_config())
        return {"schema": schema.strip(), "tables": list_tables(connection, schema)}
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.get("/api/column-suggestions")
def column_suggestions(
    source_schema: str = Query(..., min_length=1),
    source_table: str = Query(..., min_length=1),
    target_schema: str = Query(..., min_length=1),
    target_table: str = Query(..., min_length=1),
) -> Dict[str, Any]:
    """Suggest primary-key/date columns common to both tables (catalog-based)."""
    connection = None
    timings: Dict[str, float] = {}
    try:
        with timed(timings, "hana_connect"):
            connection = connect_from_config(load_hana_config())
        with timed(timings, "source_metadata"):
            source_metadata, source_pk = get_table_snapshot(
                connection, source_schema.strip(), source_table.strip()
            )
        with timed(timings, "target_metadata"):
            target_metadata, target_pk = get_table_snapshot(
                connection, target_schema.strip(), target_table.strip()
            )
        result = suggest_validation_columns(
            source_metadata, target_metadata, source_pk, target_pk
        )
        result["timings"] = timings
        return _json_safe(result)
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.post("/api/validate")
def validate(body: TableRefRequest) -> Dict[str, Any]:
    """Layer 1 (schema) + run setup.

    Layers 2 and 3 are separate, on-demand endpoints below — selecting a
    layer in the UI is what triggers its extraction, not this call.
    """
    connection = None
    timings: Dict[str, float] = {}
    source_schema, source_table = body.source_schema.strip(), body.source_table.strip()
    target_schema, target_table = body.target_schema.strip(), body.target_table.strip()
    try:
        with timed(timings, "hana_connect"):
            connection = connect_from_config(load_hana_config())
        with timed(timings, "source_metadata"):
            source_metadata, source_pk = get_table_snapshot(connection, source_schema, source_table)
        with timed(timings, "target_metadata"):
            target_metadata, target_pk = get_table_snapshot(connection, target_schema, target_table)
        with timed(timings, "schema_comparison"):
            schema_comparison = compare_schema(
                source_metadata, target_metadata, source_pk, target_pk
            )

        timings["total"] = round(sum(timings.values()), 3)
        return _json_safe(
            {
                "schema_comparison": schema_comparison,
                "source": {
                    "schema": source_schema,
                    "table": source_table,
                    "primary_keys": source_pk,
                },
                "target": {
                    "schema": target_schema,
                    "table": target_table,
                    "primary_keys": target_pk,
                },
                "run_timestamp": datetime.now(timezone.utc).isoformat(),
                "timings": timings,
            }
        )
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.post("/api/validate/schemas")
def validate_schemas(body: SchemaPairRequest) -> Dict[str, Any]:
    """Compare two schemas: table presence + matched-table schema health.

    For each table name present in both schemas, runs the same column/PK
    comparison as table-pair Layer 1 and returns compact status counts.
    Drill into a specific pair via ``POST /api/validate``.
    """
    connection = None
    timings: Dict[str, float] = {}
    source_schema = body.source_schema.strip()
    target_schema = body.target_schema.strip()
    try:
        with timed(timings, "hana_connect"):
            connection = connect_from_config(load_hana_config())
        with timed(timings, "schema_inventory"):
            inventory = compare_schemas(connection, source_schema, target_schema)
        timings["total"] = round(sum(timings.values()), 3)
        return _json_safe(
            {
                **inventory,
                "run_timestamp": datetime.now(timezone.utc).isoformat(),
                "timings": timings,
            }
        )
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.post("/api/validate/table")
def validate_table(body: TableLevelRequest) -> Dict[str, Any]:
    """Layer 2 only (row counts, keys, dates, checksum) — computed the
    moment the user selects this layer, not as part of ``/api/validate``."""
    connection = None
    timings: Dict[str, float] = {}
    try:
        with timed(timings, "hana_connect"):
            connection = connect_from_config(load_hana_config())
        source = TableRef(schema=body.source_schema.strip(), table=body.source_table.strip())
        target = TableRef(schema=body.target_schema.strip(), table=body.target_table.strip())
        with timed(timings, "source_metadata"):
            source_metadata, source_pk = get_table_snapshot(connection, source.schema, source.table)
        with timed(timings, "target_metadata"):
            target_metadata, target_pk = get_table_snapshot(connection, target.schema, target.table)

        validation = TableValidationConfig(
            key_columns=(body.key_columns.strip() if body.key_columns else None),
            date_column=(body.date_column.strip() if body.date_column else None),
            load_timestamp_column=(
                body.load_timestamp_column.strip() if body.load_timestamp_column else None
            ),
            enable_checksum=body.enable_checksum,
            checksum_max_rows=body.checksum_max_rows,
        )
        table_level_validation = build_table_level_report(
            connection,
            source,
            target,
            source_metadata,
            target_metadata,
            source_pk,
            target_pk,
            validation,
            timings=timings,
        )
        timings["total"] = round(sum(v for k, v in timings.items() if k != "total"), 3)
        return _json_safe({"table_level_validation": table_level_validation, "timings": timings})
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.post("/api/validate/column")
def validate_column(body: ColumnLevelRequest) -> Dict[str, Any]:
    """Layer 3 only (numeric/string/date/boolean column profiling) — computed on demand."""
    connection = None
    timings: Dict[str, float] = {}
    try:
        with timed(timings, "hana_connect"):
            connection = connect_from_config(load_hana_config())
        source = TableRef(schema=body.source_schema.strip(), table=body.source_table.strip())
        target = TableRef(schema=body.target_schema.strip(), table=body.target_table.strip())
        with timed(timings, "source_metadata"):
            source_metadata, _ = get_table_snapshot(connection, source.schema, source.table)
        with timed(timings, "target_metadata"):
            target_metadata, _ = get_table_snapshot(connection, target.schema, target.table)

        column_level_validation = build_column_level_report(
            connection,
            source,
            target,
            source_metadata,
            target_metadata,
            timings=timings,
            include_string_char_metrics=body.include_string_char_metrics,
        )
        timings["total"] = round(sum(v for k, v in timings.items() if k != "total"), 3)
        return _json_safe(
            {"column_level_validation": column_level_validation, "timings": timings}
        )
    except Exception as exc:  # noqa: BLE001
        raise _catalog_error(exc) from exc
    finally:
        close_connection(connection)


@app.post("/api/layer-actions")
def layer_actions(body: LayerActionsRequest) -> Dict[str, Any]:
    """Generate one short, severity-tagged action per currently-visible row.

    The rows are whatever the UI is showing right now for one layer (a full
    layer table, or one selected column's metrics in Layer 3) — small by
    construction, so no HANA round-trip and no capping needed here.
    """
    try:
        openai_config = load_openai_config()
        if body.openai_model and body.openai_model.strip():
            openai_config = OpenAIConfig(
                api_key=openai_config.api_key, model=body.openai_model.strip()
            )
        actions, usage = get_row_actions(body.rows, openai_config)
        return _json_safe(
            {
                "layer": body.layer,
                "actions": actions,
                "token_usage": usage.as_dict() if isinstance(usage, TokenUsage) else None,
                "estimated_cost_usd": estimate_cost_usd(usage, openai_config.model),
            }
        )
    except ConfigError as exc:
        logger.error("Layer actions configuration error: %s", exc)
        raise HTTPException(
            status_code=400,
            detail={"code": "config", "message": str(exc)},
        ) from exc
    except LLMSummaryError as exc:
        logger.error("Layer actions failed: %s", exc)
        raise HTTPException(
            status_code=502,
            detail={"code": "ai_summary", "message": str(exc)},
        ) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error generating layer actions")
        raise HTTPException(
            status_code=500,
            detail={"code": "internal", "message": str(exc)},
        ) from exc


@app.post("/api/ai-summary")
def ai_summary(body: AiSummaryRequest) -> Dict[str, Any]:
    """Generate the AI summary on demand from an already-computed comparison.

    Takes the ``schema_comparison``/``table_level_validation`` JSON the
    client already has from ``/api/validate`` — no HANA round-trip needed.
    """
    try:
        openai_config = load_openai_config()
        if body.openai_model and body.openai_model.strip():
            openai_config = OpenAIConfig(
                api_key=openai_config.api_key, model=body.openai_model.strip()
            )

        comparison_report = {
            "schema_comparison": body.schema_comparison,
            "table_level_validation": body.table_level_validation,
        }
        summary_text, usage = get_llm_summary(comparison_report, openai_config)

        return _json_safe(
            {
                "ai_summary": summary_text,
                "token_usage": usage.as_dict() if isinstance(usage, TokenUsage) else None,
                "estimated_cost_usd": estimate_cost_usd(usage, openai_config.model),
            }
        )
    except ConfigError as exc:
        logger.error("AI summary configuration error: %s", exc)
        raise HTTPException(
            status_code=400,
            detail={"code": "config", "message": str(exc)},
        ) from exc
    except LLMSummaryError as exc:
        logger.error("AI summary failed: %s", exc)
        raise HTTPException(
            status_code=502,
            detail={"code": "ai_summary", "message": str(exc)},
        ) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error generating AI summary")
        raise HTTPException(
            status_code=500,
            detail={"code": "internal", "message": str(exc)},
        ) from exc


# ---------------------------------------------------------------------------
# Static frontend (production build)
# ---------------------------------------------------------------------------

_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
_FRONTEND_INDEX = _FRONTEND_DIST / "index.html"

if _FRONTEND_DIST.is_dir() and _FRONTEND_INDEX.is_file():
    app.mount(
        "/assets",
        StaticFiles(directory=_FRONTEND_DIST / "assets"),
        name="assets",
    )

    @app.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(_FRONTEND_INDEX)

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> FileResponse:
        # Do not intercept API routes (already registered above).
        candidate = _FRONTEND_DIST / full_path
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_FRONTEND_INDEX)
