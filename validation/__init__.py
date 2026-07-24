"""
validation
==========

Table/column validation for SAP HANA using **direct SQL** on source and
target business tables (no catalog/monitoring views for row counts,
duplicates, date/key ranges, freshness, checksums, or content-volume
proxies).

Split by concern:

- :mod:`validation.errors` — shared exception type.
- :mod:`validation.sql_identifiers` — SQL-injection-safe identifier quoting.
- :mod:`validation.metric_definitions` — Layer 3 per-type metric catalogs
  and SQL templates (numeric/string/date/boolean).
- :mod:`validation.key_date_resolution` — key/date column resolution and
  per-type column selectors, used by both Layer 2 and Layer 3.
- :mod:`validation.compare_framework` — generic source/target comparison
  and report-row building.
- :mod:`validation.table_level` — Layer 2 (row counts, keys, dates,
  freshness, checksum).
- :mod:`validation.column_level` — Layer 3 (per-column numeric/string/
  date/boolean profiling).
- :mod:`validation.reports` — CLI-facing Layer 2 + 3 combiner.

This package's public names are re-exported here so callers can keep using
``from validation import X`` regardless of which submodule X actually lives
in.
"""

from __future__ import annotations

from validation.column_level import (
    build_column_level_report,
    collect_all_column_aggregates,
    collect_boolean_aggregates,
    collect_column_aggregates,
    collect_date_aggregates,
    collect_string_aggregates,
)
from validation.compare_framework import build_type_report_rows, compare_type_aggregates
from validation.errors import TableValidationError
from validation.key_date_resolution import (
    DATE_LIKE_DATATYPES,
    NOT_KEY_ELIGIBLE_DATATYPES,
    infer_date_column,
    infer_load_timestamp_column,
    resolve_date_columns,
    resolve_diff_key_columns,
    resolve_key_columns,
    suggest_validation_columns,
)
from validation.metric_definitions import (
    BOOLEAN_DATATYPES,
    BOOLEAN_METRIC_DEFINITIONS,
    COLUMN_METRIC_DEFINITIONS,
    COLUMN_METRIC_FIELDS,
    DATE_METRIC_DEFINITIONS,
    NUMERIC_DATATYPES,
    STRING_DATATYPES,
    STRING_METRIC_DEFINITIONS,
)
from validation.reports import build_table_validation_report
from validation.table_level import (
    METRIC_DEFINITIONS,
    build_metrics_report_table,
    build_table_level_report,
    collect_table_metrics,
    compare_table_level,
)

__all__ = [
    "TableValidationError",
    "NUMERIC_DATATYPES",
    "STRING_DATATYPES",
    "BOOLEAN_DATATYPES",
    "DATE_LIKE_DATATYPES",
    "NOT_KEY_ELIGIBLE_DATATYPES",
    "METRIC_DEFINITIONS",
    "COLUMN_METRIC_DEFINITIONS",
    "COLUMN_METRIC_FIELDS",
    "STRING_METRIC_DEFINITIONS",
    "DATE_METRIC_DEFINITIONS",
    "BOOLEAN_METRIC_DEFINITIONS",
    "resolve_key_columns",
    "resolve_diff_key_columns",
    "resolve_date_columns",
    "infer_date_column",
    "infer_load_timestamp_column",
    "suggest_validation_columns",
    "compare_type_aggregates",
    "build_type_report_rows",
    "collect_table_metrics",
    "compare_table_level",
    "build_metrics_report_table",
    "build_table_level_report",
    "collect_column_aggregates",
    "collect_string_aggregates",
    "collect_date_aggregates",
    "collect_boolean_aggregates",
    "collect_all_column_aggregates",
    "build_column_level_report",
    "build_table_validation_report",
]
