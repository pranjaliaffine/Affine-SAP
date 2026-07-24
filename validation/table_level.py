"""validation.table_level — Layer 2: row counts, keys, dates, freshness,
checksum, and cross-table deleted/inserted-row detection, all via direct SQL
on the compared business tables (no catalog/monitoring views).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from hdbcli import dbapi

from config import TableRef, TableValidationConfig
from metadata import TableMetadata
from timing import timed
from validation.compare_framework import _compare_date_bound, _compare_numeric, _compare_pair
from validation.errors import TableValidationError
from validation.key_date_resolution import (
    _columns_by_position,
    infer_load_timestamp_column,
    resolve_date_columns,
    resolve_diff_key_columns,
)
from validation.sql_identifiers import _assert_identifier, _qualified_name, _quote_ident

logger = logging.getLogger(__name__)

TableMetrics = Dict[str, Any]

METRIC_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "row_count": {
        "label": "Row Count",
        "purpose": "Detect missing or extra records after load/migration.",
        "method": "SELECT COUNT(*) FROM <table>",
    },
    "duplicate_count": {
        "label": "Duplicate Count",
        "purpose": "Unexpected duplicate business/primary keys.",
        "method": "SUM(GREATEST(group_count - 1, 0)) GROUP BY key columns",
    },
    "deleted_rows": {
        "label": "Deleted Rows",
        "purpose": "Source keys absent in target (records missing in target).",
        "method": "COUNT source rows NOT EXISTS in target on key",
    },
    "inserted_rows": {
        "label": "Inserted Rows",
        "purpose": "Target keys absent in source (extra records in target).",
        "method": "COUNT target rows NOT EXISTS in source on key",
    },
    "min_date": {
        "label": "Min Date",
        "purpose": "Missing historical data / truncated time range (lower bound).",
        "method": "SELECT MIN(<date_column>) FROM <table>",
    },
    "max_date": {
        "label": "Max Date",
        "purpose": "Stale or incomplete load (upper bound vs source).",
        "method": "SELECT MAX(<date_column>) FROM <table>",
    },
    "min_key": {
        "label": "Min Key",
        "purpose": "Key range validation (lower bound).",
        "method": "SELECT MIN(key) or MIN concatenated composite key",
    },
    "max_key": {
        "label": "Max Key",
        "purpose": "Key range validation (upper bound).",
        "method": "SELECT MAX(key) or MAX concatenated composite key",
    },
    "load_timestamp_max": {
        "label": "Load Timestamp",
        "purpose": "Freshness — latest audit/load timestamp in the table.",
        "method": "SELECT MAX(<load_timestamp_column>) FROM <table>",
    },
    "logical_content_volume": {
        "label": "Table Size (logical)",
        "purpose": "Proxy for unexpected truncation or content loss via summed NVARCHAR lengths.",
        "method": "SELECT SUM(LENGTH(TO_NVARCHAR(col)) ...) FROM <table>",
    },
    "checksum_sha256": {
        "label": "Checksum/Hash",
        "purpose": "Quick equality fingerprint over row content (optional).",
        "method": "HASH_SHA256 aggregate over ordered row hashes",
    },
}


def _key_expr(key_columns: Sequence[str]) -> str:
    """Build a single SQL expression usable in MIN()/MAX()/GROUP BY for one
    or more key columns (composite keys are concatenated as text)."""
    if len(key_columns) == 1:
        return _quote_ident(key_columns[0])
    return " || '|' || ".join(
        f"TO_NVARCHAR({_quote_ident(c)})" for c in key_columns
    )


def _collect_core_metrics(
    connection: dbapi.Connection,
    qualified: str,
    metadata: TableMetadata,
    key_columns: Sequence[str],
    date_columns: Sequence[str],
    load_column: Optional[str],
) -> Dict[str, Any]:
    """Fetch row_count, duplicate_count, min/max key, min/max date (per date
    column), load_timestamp_max and logical_content_volume in ONE SQL
    round-trip.

    Every metric here is a single-row aggregate (or a scalar subquery, for
    duplicate_count which needs its own GROUP BY) over the same table, so
    they can all ride in one SELECT instead of one query per metric.
    """
    columns = _columns_by_position(metadata)
    content_volume_expr = (
        " + ".join(f"LENGTH(IFNULL(TO_NVARCHAR({_quote_ident(c)}), ''))" for c in columns)
        if columns
        else "NULL"
    )

    select_parts = ["COUNT(*)"]
    labels = ["row_count"]

    if key_columns:
        key_expr = _key_expr(key_columns)
        key_list = ", ".join(_quote_ident(c) for c in key_columns)
        select_parts.append(f"MIN({key_expr})")
        labels.append("min_key")
        select_parts.append(f"MAX({key_expr})")
        labels.append("max_key")
        # Scalar subquery: its own GROUP BY, independent of the outer
        # (non-grouped) aggregates above, but still one SQL statement.
        select_parts.append(
            "(SELECT COALESCE(SUM(CASE WHEN cnt > 1 THEN cnt - 1 ELSE 0 END), 0) "
            f"FROM (SELECT COUNT(*) AS cnt FROM {qualified} GROUP BY {key_list}) dup_t)"
        )
        labels.append("duplicate_count")

    for date_column in date_columns:
        col = _quote_ident(date_column)
        select_parts.append(f"MIN({col})")
        labels.append(f"date::{date_column}::min")
        select_parts.append(f"MAX({col})")
        labels.append(f"date::{date_column}::max")

    if load_column:
        select_parts.append(f"MAX({_quote_ident(load_column)})")
        labels.append("load_timestamp_max")

    select_parts.append(f"SUM({content_volume_expr})")
    labels.append("logical_content_volume")

    sql = f"SELECT {', '.join(select_parts)} FROM {qualified}"

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
    except dbapi.Error as exc:
        message = f"Failed to read core metrics for {qualified}: {exc}"
        logger.error(message)
        raise TableValidationError(message) from exc

    values = dict(zip(labels, row)) if row else {}

    date_ranges = {
        date_column: {
            "min": values.get(f"date::{date_column}::min"),
            "max": values.get(f"date::{date_column}::max"),
        }
        for date_column in date_columns
    }

    result: Dict[str, Any] = {
        "row_count": values.get("row_count"),
        "min_key": values.get("min_key"),
        "max_key": values.get("max_key"),
        "duplicate_count": (
            int(values["duplicate_count"]) if "duplicate_count" in values else None
        ),
        "date_ranges": date_ranges,
        "load_timestamp_max": values.get("load_timestamp_max"),
        "logical_content_volume": (
            int(values["logical_content_volume"])
            if values.get("logical_content_volume") is not None
            else None
        ),
    }
    return result


def _table_checksum(
    connection: dbapi.Connection,
    qualified: str,
    metadata: TableMetadata,
    key_columns: Sequence[str],
) -> Optional[str]:
    """Row-order-independent SHA-256 fingerprint of the whole table's content.

    Each row is hashed individually, then those hashes are concatenated in a
    deterministic key order (or column[0] order, if no key) and hashed again
    — so two tables with identical rows in a different physical order still
    match.
    """
    columns = _columns_by_position(metadata)
    if not columns:
        return None

    concat = " || '|' || ".join(
        f"IFNULL(TO_NVARCHAR({_quote_ident(c)}), '')" for c in columns
    )
    order_cols = key_columns if key_columns else columns[:1]
    order = ", ".join(_quote_ident(c) for c in order_cols)
    sql = f"""
        SELECT HASH_SHA256(
            STRING_AGG(
                TO_NVARCHAR(HASH_SHA256({concat})),
                ','
                ORDER BY {order}
            )
        )
        FROM {qualified}
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
            if not row or row[0] is None:
                return None
            raw = row[0]
            if isinstance(raw, (bytes, bytearray)):
                return raw.hex()
            return str(raw)
    except dbapi.Error as exc:
        logger.warning("Checksum query failed for %s: %s", qualified, exc)
        return None


def _not_exists_count(
    from_qualified: str, to_qualified: str, key_columns: Sequence[str]
) -> str:
    """Build a scalar-subquery SQL fragment counting `from_qualified` rows
    whose key has no match in `to_qualified` (an anti-join count)."""
    alias_a, alias_b = "a", "b"
    join = " AND ".join(
        f"{alias_a}.{_quote_ident(c)} = {alias_b}.{_quote_ident(c)}"
        for c in key_columns
    )
    return (
        f"(SELECT COUNT(*) FROM {from_qualified} {alias_a} "
        f"WHERE NOT EXISTS (SELECT 1 FROM {to_qualified} {alias_b} WHERE {join}))"
    )


def _cross_table_key_diff(
    connection: dbapi.Connection,
    src_qualified: str,
    tgt_qualified: str,
    key_columns: Sequence[str],
) -> Tuple[int, int]:
    """Return (deleted_rows, inserted_rows) via ONE query with two scalar
    subqueries, instead of two separate NOT EXISTS queries."""
    sql = (
        "SELECT "
        f"{_not_exists_count(src_qualified, tgt_qualified, key_columns)}, "
        f"{_not_exists_count(tgt_qualified, src_qualified, key_columns)} "
        "FROM DUMMY"
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
    except dbapi.Error as exc:
        message = f"Failed to read deleted/inserted row counts: {exc}"
        logger.error(message)
        raise TableValidationError(message) from exc

    if not row:
        return 0, 0
    return int(row[0] or 0), int(row[1] or 0)


def collect_table_metrics(
    connection: dbapi.Connection,
    table: TableRef,
    metadata: TableMetadata,
    validation: TableValidationConfig,
    key_columns: Sequence[str],
) -> TableMetrics:
    """Run direct-SQL table-level metrics for one table."""
    qualified = _qualified_name(table.schema, table.table)
    logger.info("Collecting table-level metrics (direct SQL) for %s", qualified)

    date_columns = resolve_date_columns(validation.date_column, metadata)
    load_column = validation.load_timestamp_column or infer_load_timestamp_column(metadata)
    # Defensive: a configured/inferred load column may not exist on THIS
    # table (same class of issue date columns have — see resolve_date_columns).
    if load_column and load_column not in metadata:
        load_column = None

    metrics: TableMetrics = {
        "schema": table.schema,
        "table": table.table,
        "key_columns": list(key_columns),
        "date_columns_used": date_columns,
        "load_timestamp_column_used": load_column,
        "sql_only": True,
    }

    if not key_columns:
        metrics["key_columns_note"] = (
            "Set VALIDATION_KEY_COLUMNS or define a primary key for duplicate, "
            "key-range, deleted, and inserted metrics."
        )
    for col in date_columns:
        _assert_identifier(col, "date column")
    if load_column:
        _assert_identifier(load_column, "load timestamp column")

    metrics.update(
        _collect_core_metrics(
            connection, qualified, metadata, key_columns, date_columns, load_column
        )
    )

    if validation.enable_checksum and metrics["row_count"] is not None:
        max_rows = validation.checksum_max_rows
        row_count = int(metrics["row_count"])
        if row_count <= max_rows:
            metrics["checksum_sha256"] = _table_checksum(
                connection, qualified, metadata, key_columns
            )
        else:
            metrics["checksum_sha256"] = None
            metrics["checksum_note"] = (
                f"Skipped: row_count {row_count} exceeds "
                f"VALIDATION_CHECKSUM_MAX_ROWS ({max_rows})."
            )
    else:
        metrics["checksum_sha256"] = None
        if not validation.enable_checksum:
            metrics["checksum_note"] = "Disabled (VALIDATION_ENABLE_CHECKSUM=false)."

    return metrics


def compare_table_level(
    connection: dbapi.Connection,
    source: TableRef,
    target: TableRef,
    source_metrics: TableMetrics,
    target_metrics: TableMetrics,
    key_columns: Sequence[str],
) -> Dict[str, Any]:
    """Compare source vs target table-level metrics."""
    # Metrics with a meaningful numeric delta vs metrics compared by equality
    # only (dates/keys/hashes) — see _compare_numeric / _compare_pair.
    numeric_keys = ("row_count", "duplicate_count", "logical_content_volume")
    pair_keys = ("min_key", "max_key", "load_timestamp_max", "checksum_sha256")

    comparison: Dict[str, Any] = {
        key: _compare_numeric(source_metrics.get(key), target_metrics.get(key), key)
        for key in numeric_keys
    }
    comparison.update(
        (key, _compare_pair(source_metrics.get(key), target_metrics.get(key)))
        for key in pair_keys
    )

    source_ranges = source_metrics.get("date_ranges") or {}
    target_ranges = target_metrics.get("date_ranges") or {}
    for col in sorted(set(source_ranges) | set(target_ranges)):
        comparison[f"min_date::{col}"] = _compare_date_bound(
            source_ranges, target_ranges, col, "min"
        )
        comparison[f"max_date::{col}"] = _compare_date_bound(
            source_ranges, target_ranges, col, "max"
        )

    if key_columns:
        src_q = _qualified_name(source.schema, source.table)
        tgt_q = _qualified_name(target.schema, target.table)
        deleted_rows, inserted_rows = _cross_table_key_diff(
            connection, src_q, tgt_q, key_columns
        )
        comparison["deleted_rows"] = deleted_rows
        comparison["inserted_rows"] = inserted_rows
    else:
        comparison["deleted_rows"] = None
        comparison["inserted_rows"] = None

    return comparison


def build_metrics_report_table(
    source_metrics: TableMetrics,
    target_metrics: TableMetrics,
    comparison: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Build rows for Markdown tables: metric, purpose, source, target, match."""
    rows: List[Dict[str, Any]] = []

    per_side_keys = (
        "row_count",
        "duplicate_count",
        "min_key",
        "max_key",
        "load_timestamp_max",
        "logical_content_volume",
        "checksum_sha256",
    )
    for key in per_side_keys:
        defn = METRIC_DEFINITIONS[key]
        cmp_entry = comparison.get(key)
        if isinstance(cmp_entry, dict) and "source" in cmp_entry:
            src_val = cmp_entry.get("source")
            tgt_val = cmp_entry.get("target")
            match = cmp_entry.get("match")
            delta = cmp_entry.get("delta")
        else:
            src_val = source_metrics.get(key)
            tgt_val = target_metrics.get(key)
            match = src_val == tgt_val if src_val is not None or tgt_val is not None else None
            delta = None
        rows.append(
            {
                "metric": defn["label"],
                "metric_key": key,
                "purpose": defn["purpose"],
                "sql_method": defn["method"],
                "source": src_val,
                "target": tgt_val,
                "delta": delta,
                "match": match,
                "note": cmp_entry.get("note") if isinstance(cmp_entry, dict) else None,
            }
        )

    # One row per selected date column, per bound (min/max) — a date column
    # is no longer required to exist on both tables (see resolve_date_columns).
    date_cols = sorted(
        set(source_metrics.get("date_ranges") or {}) | set(target_metrics.get("date_ranges") or {})
    )
    for col in date_cols:
        for bound, label, purpose in (
            (
                "min",
                f"Min Date ({col})",
                "Missing historical data / truncated time range (lower bound).",
            ),
            (
                "max",
                f"Max Date ({col})",
                "Stale or incomplete load (upper bound vs source).",
            ),
        ):
            key = f"{bound}_date::{col}"
            cmp_entry = comparison.get(key) or {}
            rows.append(
                {
                    "metric": label,
                    "metric_key": key,
                    "purpose": purpose,
                    "sql_method": f"SELECT {bound.upper()}({col}) FROM <table>",
                    "source": cmp_entry.get("source"),
                    "target": cmp_entry.get("target"),
                    "delta": None,
                    "match": cmp_entry.get("match"),
                    "note": cmp_entry.get("note"),
                }
            )

    # deleted_rows counts source-only keys, inserted_rows counts target-only
    # keys — same row shape, just mirrored across source/target.
    for key, is_deleted in (("deleted_rows", True), ("inserted_rows", False)):
        defn = METRIC_DEFINITIONS[key]
        val = comparison.get(key)
        zero_if_present = 0 if val is not None else None
        rows.append(
            {
                "metric": defn["label"],
                "metric_key": key,
                "purpose": defn["purpose"],
                "sql_method": defn["method"],
                "source": val if is_deleted else zero_if_present,
                "target": zero_if_present if is_deleted else val,
                "delta": val,
                "match": (val == 0) if val is not None else None,
                "note": comparison.get("row_diff_note") if val is None else None,
            }
        )

    return rows


def build_table_level_report(
    connection: dbapi.Connection,
    source: TableRef,
    target: TableRef,
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
    source_pk: Sequence[str],
    target_pk: Sequence[str],
    validation: TableValidationConfig,
    timings: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Layer 2 only: row counts, keys, dates, checksum. See
    :func:`validation.reports.build_table_validation_report` for the
    combined Layer 2 + 3 report."""
    if timings is None:
        timings = {}

    diff_keys, key_note = resolve_diff_key_columns(
        validation, source_metadata, target_metadata, source_pk, target_pk
    )

    with timed(timings, "table_metrics_source"):
        source_metrics = collect_table_metrics(
            connection, source, source_metadata, validation, diff_keys
        )
    with timed(timings, "table_metrics_target"):
        target_metrics = collect_table_metrics(
            connection, target, target_metadata, validation, diff_keys
        )
    with timed(timings, "table_level_comparison"):
        comparison = compare_table_level(
            connection,
            source,
            target,
            source_metrics,
            target_metrics,
            diff_keys,
        )
    if key_note:
        comparison["key_columns_note"] = key_note
    if not diff_keys:
        comparison["row_diff_note"] = (
            "Deleted/inserted counts need VALIDATION_KEY_COLUMNS or a primary key."
        )

    return {
        "data_source": "direct_sql_on_business_tables",
        "metric_definitions": METRIC_DEFINITIONS,
        "metrics_report_table": build_metrics_report_table(
            source_metrics, target_metrics, comparison
        ),
        "source": source_metrics,
        "target": target_metrics,
        "comparison": comparison,
    }
