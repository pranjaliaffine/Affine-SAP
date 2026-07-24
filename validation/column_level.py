"""validation.column_level — Layer 3: per-column profiling for every
numeric, string, date, and boolean column. Each type's aggregates ride in a
single flat SELECT (no GROUP BY), and :func:`collect_all_column_aggregates`
merges all four types into ONE round-trip per table.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Sequence, Tuple

from hdbcli import dbapi

from config import TableRef
from metadata import TableMetadata
from timing import timed
from validation.compare_framework import build_type_report_rows, compare_type_aggregates
from validation.errors import TableValidationError
from validation.key_date_resolution import (
    _boolean_columns,
    _date_columns,
    _numeric_columns,
    _string_columns,
)
from validation.metric_definitions import (
    BOOLEAN_METRIC_DEFINITIONS,
    COLUMN_METRIC_DEFINITIONS,
    COLUMN_METRIC_FIELDS,
    DATE_METRIC_DEFINITIONS,
    STRING_METRIC_DEFINITIONS,
    _BOOLEAN_AGG_SQL_TEMPLATES,
    _COLUMN_AGG_SQL_TEMPLATES,
    _DATE_AGG_SQL_TEMPLATES,
    _EXPENSIVE_STRING_METRIC_FIELDS,
    _EXPENSIVE_STRING_SQL_FIELDS,
    _FLOAT_TOLERANT_FIELDS,
    _SQL_COLUMN_METRIC_FIELDS,
    _STRING_AGG_SQL_TEMPLATES,
    _STRING_FLOAT_TOLERANT_FIELDS,
)
from validation.sql_identifiers import _qualified_name, _quote_ident

logger = logging.getLogger(__name__)


def _numeric_agg_select(col: str) -> Tuple[str, ...]:
    """SUM/AVG/STDDEV/VAR/MEDIAN on a column's native DECIMAL type can hit
    HANA's decimal-aggregation precision limit on wide/large tables ("numeric
    overflow"). Casting to DOUBLE avoids that; MIN/MAX/COUNT stay on the
    native type since they can't overflow and should show exact values."""
    c = _quote_ident(col)
    d = f"TO_DOUBLE({c})"
    return tuple(
        _COLUMN_AGG_SQL_TEMPLATES[field].format(c=c, d=d) for field in _SQL_COLUMN_METRIC_FIELDS
    )


def _derive_numeric_columns(
    raw_columns: Dict[str, Dict[str, Any]], row_count: Any
) -> Dict[str, Any]:
    """Add null_count = row_count - non_null_count to each numeric column's
    raw SQL-computed fields (null_count isn't itself a SQL-computed field —
    see _SQL_COLUMN_METRIC_FIELDS)."""
    columns: Dict[str, Any] = {}
    for col, col_values_raw in raw_columns.items():
        col_values = dict(col_values_raw)
        non_null_count = col_values.get("non_null_count")
        col_values["null_count"] = (
            int(row_count) - int(non_null_count)
            if row_count is not None and non_null_count is not None
            else None
        )
        columns[col] = col_values
    return columns


def collect_column_aggregates(
    connection: dbapi.Connection,
    qualified: str,
    metadata: TableMetadata,
) -> Dict[str, Any]:
    """Column-level aggregations for every numeric column, in ONE query.

    For each numeric column c: SUM, AVG, MIN, MAX, STDDEV, VAR, MEDIAN,
    COUNT(DISTINCT c), COUNT(c) [non-null], and sign breakdown
    (negative/zero/positive counts) via SUM(CASE ...). All numeric columns
    ride in the same SELECT as scalar aggregates over the whole table, so
    this is one round-trip regardless of how many numeric columns exist.
    """
    numeric_columns = _numeric_columns(metadata)
    if not numeric_columns:
        return {"row_count": None, "columns": {}}

    select_parts = ["COUNT(*)"]
    labels = ["row_count"]
    for col in numeric_columns:
        select_parts.extend(_numeric_agg_select(col))
        labels.extend(f"{col}::{field}" for field in _SQL_COLUMN_METRIC_FIELDS)

    sql = f"SELECT {', '.join(select_parts)} FROM {qualified}"

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
    except dbapi.Error as exc:
        message = f"Failed to read column aggregates for {qualified}: {exc}"
        logger.error(message)
        raise TableValidationError(message) from exc

    values = dict(zip(labels, row)) if row else {}
    row_count = values.get("row_count")
    raw_columns = {
        col: {field: values.get(f"{col}::{field}") for field in _SQL_COLUMN_METRIC_FIELDS}
        for col in numeric_columns
    }
    return {"row_count": row_count, "columns": _derive_numeric_columns(raw_columns, row_count)}


def _collect_typed_aggregates(
    connection: dbapi.Connection,
    qualified: str,
    columns: Sequence[str],
    sql_templates: Dict[str, str],
    label: str,
) -> Dict[str, Any]:
    """Shared batched-aggregate collector for string/date/boolean columns —
    same one-query-per-table pattern as :func:`collect_column_aggregates`,
    just without the DOUBLE-cast overflow dodge numeric columns need.
    Returns raw SQL field values per column; per-type wrappers below derive
    the final metrics (e.g. null_count, uppercase_pct) in Python.
    """
    if not columns:
        return {"row_count": None, "columns": {}}

    select_parts = ["COUNT(*)"]
    labels = ["row_count"]
    fields = tuple(sql_templates.keys())

    for col in columns:
        c = _quote_ident(col)
        select_parts.extend(sql_templates[f].format(c=c) for f in fields)
        labels.extend(f"{col}::{f}" for f in fields)

    sql = f"SELECT {', '.join(select_parts)} FROM {qualified}"

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
    except dbapi.Error as exc:
        message = f"Failed to read {label} aggregates for {qualified}: {exc}"
        logger.error(message)
        raise TableValidationError(message) from exc

    values = dict(zip(labels, row)) if row else {}
    row_count = values.get("row_count")
    columns_out = {col: {f: values.get(f"{col}::{f}") for f in fields} for col in columns}
    return {"row_count": row_count, "columns": columns_out}


def _derive_string_columns(
    raw_columns: Dict[str, Dict[str, Any]], row_count: Any
) -> Dict[str, Any]:
    """Turn raw string SQL fields into final metrics: null_count from
    row_count/non_null_count, and uppercase_pct/lowercase_pct from the raw
    upper_count/lower_count (computed in Python, not SQL, to avoid a
    division-by-zero when a column has zero non-null values)."""
    columns: Dict[str, Any] = {}
    for col, vals in raw_columns.items():
        non_null = vals.get("non_null_count")
        null_count = (
            int(row_count) - int(non_null)
            if row_count is not None and non_null is not None
            else None
        )
        upper = vals.get("upper_count")
        lower = vals.get("lower_count")
        columns[col] = {
            "null_count": null_count,
            "blank_count": vals.get("blank_count"),
            "distinct_count": vals.get("distinct_count"),
            "avg_length": vals.get("avg_length"),
            "max_length": vals.get("max_length"),
            "min_length": vals.get("min_length"),
            "special_char_count": vals.get("special_char_count"),
            "numeric_only_count": vals.get("numeric_only_count"),
            "alphabetic_only_count": vals.get("alphabetic_only_count"),
            "mixed_count": vals.get("mixed_count"),
            "uppercase_pct": (
                round(100.0 * upper / non_null, 2) if non_null and upper is not None else None
            ),
            "lowercase_pct": (
                round(100.0 * lower / non_null, 2) if non_null and lower is not None else None
            ),
            "leading_space_count": vals.get("leading_space_count"),
            "trailing_space_count": vals.get("trailing_space_count"),
        }
    return columns


def _derive_date_columns(raw_columns: Dict[str, Dict[str, Any]], row_count: Any) -> Dict[str, Any]:
    """Add null_count = row_count - non_null_count to each date column's raw
    SQL-computed fields."""
    columns: Dict[str, Any] = {}
    for col, vals in raw_columns.items():
        non_null = vals.get("non_null_count")
        null_count = (
            int(row_count) - int(non_null)
            if row_count is not None and non_null is not None
            else None
        )
        columns[col] = {
            "null_count": null_count,
            "min_date": vals.get("min_date"),
            "max_date": vals.get("max_date"),
            "invalid_dates": vals.get("invalid_dates"),
            "future_dates": vals.get("future_dates"),
            "past_threshold_dates": vals.get("past_threshold_dates"),
            "weekend_count": vals.get("weekend_count"),
        }
    return columns


def _derive_boolean_columns(raw_columns: Dict[str, Dict[str, Any]], row_count: Any) -> Dict[str, Any]:
    """Derive null_count = row_count - true_count - false_count for each
    boolean column (booleans have no non_null_count field to subtract from,
    unlike the other three types)."""
    columns: Dict[str, Any] = {}
    for col, vals in raw_columns.items():
        true_count = vals.get("true_count")
        false_count = vals.get("false_count")
        null_count = (
            int(row_count) - int(true_count or 0) - int(false_count or 0)
            if row_count is not None and true_count is not None and false_count is not None
            else None
        )
        columns[col] = {
            "true_count": true_count,
            "false_count": false_count,
            "null_count": null_count,
        }
    return columns


def collect_string_aggregates(
    connection: dbapi.Connection, qualified: str, metadata: TableMetadata
) -> Dict[str, Any]:
    """String-column profiling for every CHAR/VARCHAR/NVARCHAR/... column,
    in one query: null/blank/distinct counts, length stats, character-class
    breakdown (numeric-only/alphabetic-only/mixed/special), case share, and
    leading/trailing whitespace counts."""
    raw = _collect_typed_aggregates(
        connection, qualified, _string_columns(metadata), _STRING_AGG_SQL_TEMPLATES, "string"
    )
    return {
        "row_count": raw["row_count"],
        "columns": _derive_string_columns(raw["columns"], raw["row_count"]),
    }


def collect_date_aggregates(
    connection: dbapi.Connection, qualified: str, metadata: TableMetadata
) -> Dict[str, Any]:
    """Date-column profiling for every DATE/TIME/TIMESTAMP/... column, in one
    query: missing (null) count, min/max, sentinel/invalid-year count,
    future-date count, pre-1970 count, and weekend count."""
    raw = _collect_typed_aggregates(
        connection, qualified, _date_columns(metadata), _DATE_AGG_SQL_TEMPLATES, "date"
    )
    return {
        "row_count": raw["row_count"],
        "columns": _derive_date_columns(raw["columns"], raw["row_count"]),
    }


def collect_boolean_aggregates(
    connection: dbapi.Connection, qualified: str, metadata: TableMetadata
) -> Dict[str, Any]:
    """Boolean-column profiling for every BOOLEAN column, in one query:
    true/false/null counts."""
    raw = _collect_typed_aggregates(
        connection, qualified, _boolean_columns(metadata), _BOOLEAN_AGG_SQL_TEMPLATES, "boolean"
    )
    return {
        "row_count": raw["row_count"],
        "columns": _derive_boolean_columns(raw["columns"], raw["row_count"]),
    }


def collect_all_column_aggregates(
    connection: dbapi.Connection,
    qualified: str,
    metadata: TableMetadata,
    *,
    include_string_char_metrics: bool = True,
) -> Dict[str, Dict[str, Any]]:
    """Numeric + string + date + boolean column profiling for one table in a
    SINGLE SQL round-trip (instead of one round-trip per type). Every field
    across all four type templates is a flat scalar aggregate over the same
    table with no GROUP BY, so they can all ride in one SELECT. Returns
    {"numeric": {...}, "string": {...}, "date": {...}, "boolean": {...}},
    each shaped like the corresponding single-type collect_*_aggregates().

    ``include_string_char_metrics=False`` drops the 6 LIKE_REGEXPR-based
    string metrics (special/numeric-only/alphabetic-only/mixed/upper/lower)
    from the SELECT entirely — measured as the dominant cost of this query
    on wide/large tables, since every other field here is a plain aggregate.
    """
    numeric_columns = _numeric_columns(metadata)
    string_columns = _string_columns(metadata)
    date_columns = _date_columns(metadata)
    boolean_columns = _boolean_columns(metadata)

    if not (numeric_columns or string_columns or date_columns or boolean_columns):
        empty = {"row_count": None, "columns": {}}
        return {"numeric": empty, "string": empty, "date": empty, "boolean": empty}

    type_specs = (
        ("numeric", numeric_columns, None),
        ("string", string_columns, _STRING_AGG_SQL_TEMPLATES),
        ("date", date_columns, _DATE_AGG_SQL_TEMPLATES),
        ("boolean", boolean_columns, _BOOLEAN_AGG_SQL_TEMPLATES),
    )

    select_parts = ["COUNT(*)"]
    labels = ["row_count"]
    for type_name, columns, templates in type_specs:
        if type_name == "numeric":
            for col in columns:
                select_parts.extend(_numeric_agg_select(col))
                labels.extend(f"numeric::{col}::{field}" for field in _SQL_COLUMN_METRIC_FIELDS)
        else:
            fields = tuple(templates.keys())
            if type_name == "string" and not include_string_char_metrics:
                fields = tuple(f for f in fields if f not in _EXPENSIVE_STRING_SQL_FIELDS)
            for col in columns:
                c = _quote_ident(col)
                select_parts.extend(templates[f].format(c=c) for f in fields)
                labels.extend(f"{type_name}::{col}::{f}" for f in fields)

    sql = f"SELECT {', '.join(select_parts)} FROM {qualified}"

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
    except dbapi.Error as exc:
        message = f"Failed to read column aggregates for {qualified}: {exc}"
        logger.error(message)
        raise TableValidationError(message) from exc

    values = dict(zip(labels, row)) if row else {}
    row_count = values.get("row_count")

    def raw_for(type_name: str, columns: Sequence[str], fields: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        return {
            col: {field: values.get(f"{type_name}::{col}::{field}") for field in fields}
            for col in columns
        }

    numeric_raw = raw_for("numeric", numeric_columns, _SQL_COLUMN_METRIC_FIELDS)
    string_raw = raw_for("string", string_columns, tuple(_STRING_AGG_SQL_TEMPLATES.keys()))
    date_raw = raw_for("date", date_columns, tuple(_DATE_AGG_SQL_TEMPLATES.keys()))
    boolean_raw = raw_for("boolean", boolean_columns, tuple(_BOOLEAN_AGG_SQL_TEMPLATES.keys()))

    return {
        "numeric": {"row_count": row_count, "columns": _derive_numeric_columns(numeric_raw, row_count)},
        "string": {"row_count": row_count, "columns": _derive_string_columns(string_raw, row_count)},
        "date": {"row_count": row_count, "columns": _derive_date_columns(date_raw, row_count)},
        "boolean": {"row_count": row_count, "columns": _derive_boolean_columns(boolean_raw, row_count)},
    }


def build_column_level_report(
    connection: dbapi.Connection,
    source: TableRef,
    target: TableRef,
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
    timings: Optional[Dict[str, float]] = None,
    *,
    include_string_char_metrics: bool = True,
) -> Dict[str, Any]:
    """Layer 3: per-column profiling for every numeric, string, date, and
    boolean column — ONE batched query per table (2 queries total,
    regardless of how many columns or types exist).

    ``include_string_char_metrics=False`` skips the 6 regex-based string
    character-class metrics (see :func:`collect_all_column_aggregates`) —
    the dominant cost of this report on wide/large tables.
    """
    if timings is None:
        timings = {}

    src_q = _qualified_name(source.schema, source.table)
    tgt_q = _qualified_name(target.schema, target.table)

    with timed(timings, "column_aggregates_source"):
        source_all = collect_all_column_aggregates(
            connection, src_q, source_metadata, include_string_char_metrics=include_string_char_metrics
        )
    with timed(timings, "column_aggregates_target"):
        target_all = collect_all_column_aggregates(
            connection, tgt_q, target_metadata, include_string_char_metrics=include_string_char_metrics
        )

    source_numeric, source_string, source_date, source_boolean = (
        source_all["numeric"], source_all["string"], source_all["date"], source_all["boolean"]
    )
    target_numeric, target_string, target_date, target_boolean = (
        target_all["numeric"], target_all["string"], target_all["date"], target_all["boolean"]
    )

    string_metric_fields = tuple(STRING_METRIC_DEFINITIONS.keys())
    if not include_string_char_metrics:
        string_metric_fields = tuple(
            f for f in string_metric_fields if f not in _EXPENSIVE_STRING_METRIC_FIELDS
        )

    with timed(timings, "column_level_comparison"):
        numeric_comparison = compare_type_aggregates(
            source_numeric, target_numeric, COLUMN_METRIC_FIELDS, _FLOAT_TOLERANT_FIELDS
        )
        string_comparison = compare_type_aggregates(
            source_string,
            target_string,
            string_metric_fields,
            _STRING_FLOAT_TOLERANT_FIELDS,
        )
        date_comparison = compare_type_aggregates(
            source_date, target_date, tuple(DATE_METRIC_DEFINITIONS.keys())
        )
        boolean_comparison = compare_type_aggregates(
            source_boolean, target_boolean, tuple(BOOLEAN_METRIC_DEFINITIONS.keys())
        )

    report_rows = (
        build_type_report_rows(numeric_comparison, COLUMN_METRIC_DEFINITIONS, "numeric")
        + build_type_report_rows(string_comparison, STRING_METRIC_DEFINITIONS, "string")
        + build_type_report_rows(date_comparison, DATE_METRIC_DEFINITIONS, "date")
        + build_type_report_rows(boolean_comparison, BOOLEAN_METRIC_DEFINITIONS, "boolean")
    )

    return {
        "metric_definitions": {
            **COLUMN_METRIC_DEFINITIONS,
            **STRING_METRIC_DEFINITIONS,
            **DATE_METRIC_DEFINITIONS,
            **BOOLEAN_METRIC_DEFINITIONS,
        },
        "source": {
            "numeric": source_numeric,
            "string": source_string,
            "date": source_date,
            "boolean": source_boolean,
        },
        "target": {
            "numeric": target_numeric,
            "string": target_string,
            "date": target_date,
            "boolean": target_boolean,
        },
        "comparison": {
            "numeric": numeric_comparison,
            "string": string_comparison,
            "date": date_comparison,
            "boolean": boolean_comparison,
        },
        "report_rows": report_rows,
    }
