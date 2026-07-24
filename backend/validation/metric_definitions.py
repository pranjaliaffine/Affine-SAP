"""validation.metric_definitions — Layer 3 (column-level) type system.

Per-datatype constants: which HANA datatypes belong to each profiling type
(numeric/string/date/boolean), the metric catalog for each (label + purpose +
SQL method, shown in the UI), the SQL expression template per metric, and
which fields need float-tolerant comparison (see
:mod:`validation.compare_framework`).
"""

from __future__ import annotations

from typing import Dict, Tuple

NUMERIC_DATATYPES = {
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "DECIMAL",
    "SMALLDECIMAL",
    "REAL",
    "DOUBLE",
    "FLOAT",
}

# Column-level aggregation catalog (purpose + SQL method), mirrors METRIC_DEFINITIONS.
COLUMN_METRIC_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "sum": {
        "label": "Sum",
        "purpose": "Detects value drift/corruption even when row counts match.",
        "method": "SUM(col)",
    },
    "avg": {
        "label": "Average",
        "purpose": "Central tendency check.",
        "method": "AVG(col)",
    },
    "min": {
        "label": "Min",
        "purpose": "Lower-bound range check.",
        "method": "MIN(col)",
    },
    "max": {
        "label": "Max",
        "purpose": "Upper-bound range check.",
        "method": "MAX(col)",
    },
    "stddev": {
        "label": "Std Dev",
        "purpose": "Spread/distribution drift, e.g. outliers.",
        "method": "STDDEV(col)",
    },
    "variance": {
        "label": "Variance",
        "purpose": "Spread/distribution drift (STDDEV squared).",
        "method": "VAR(col)",
    },
    "median": {
        "label": "Median",
        "purpose": "Central tendency, robust to outliers vs AVG.",
        "method": "MEDIAN(col)",
    },
    "distinct_count": {
        "label": "Distinct Count",
        "purpose": "Cardinality check — truncation/dedup issues.",
        "method": "COUNT(DISTINCT col)",
    },
    "non_null_count": {
        "label": "Non-Null Count",
        "purpose": "Detects unexpected nulls introduced in load.",
        "method": "COUNT(col)",
    },
    "null_count": {
        "label": "Null Count",
        "purpose": "Detects unexpected nulls introduced in load.",
        "method": "row_count - COUNT(col)",
    },
    "negative_count": {
        "label": "Negative Count",
        "purpose": "Flags impossible/invalid negative values.",
        "method": "SUM(CASE WHEN col < 0 THEN 1 ELSE 0 END)",
    },
    "zero_count": {
        "label": "Zero Count",
        "purpose": "Flags suspicious defaulting/blanking to zero.",
        "method": "SUM(CASE WHEN col = 0 THEN 1 ELSE 0 END)",
    },
    "positive_count": {
        "label": "Positive Count",
        "purpose": "Sign breakdown, complements negative/zero counts.",
        "method": "SUM(CASE WHEN col > 0 THEN 1 ELSE 0 END)",
    },
}

# All column-level metric field names, in report order (drives the SELECT
# list, the comparison, and the report-table builder so they can't drift).
COLUMN_METRIC_FIELDS: Tuple[str, ...] = tuple(COLUMN_METRIC_DEFINITIONS.keys())
# Same fields computed directly in SQL — everything except "null_count",
# which is derived in Python as row_count - non_null_count.
_SQL_COLUMN_METRIC_FIELDS: Tuple[str, ...] = tuple(
    f for f in COLUMN_METRIC_FIELDS if f != "null_count"
)

# SQL expression template per SQL-computed field. "{c}" is the quoted column
# (used where overflow can't happen and native precision should show), "{d}"
# is the same column cast to DOUBLE (used where DECIMAL aggregation could
# overflow on wide/large tables — see collect_column_aggregates).
_COLUMN_AGG_SQL_TEMPLATES: Dict[str, str] = {
    "sum": "SUM({d})",
    "avg": "AVG({d})",
    "min": "MIN({c})",
    "max": "MAX({c})",
    "stddev": "STDDEV({d})",
    "variance": "VAR({d})",
    "median": "MEDIAN({d})",
    "distinct_count": "COUNT(DISTINCT {c})",
    "non_null_count": "COUNT({c})",
    "negative_count": "SUM(CASE WHEN {c} < 0 THEN 1 ELSE 0 END)",
    "zero_count": "SUM(CASE WHEN {c} = 0 THEN 1 ELSE 0 END)",
    "positive_count": "SUM(CASE WHEN {c} > 0 THEN 1 ELSE 0 END)",
}

# Fields where two independent runs over identical data can differ by
# floating-point noise (non-associative summation order) — compared with a
# tolerance instead of exact equality. See _compare_type_metric.
_FLOAT_TOLERANT_FIELDS = {"sum", "avg", "stddev", "variance"}

# ---------------------------------------------------------------------------
# String columns
# ---------------------------------------------------------------------------

STRING_DATATYPES = {"CHAR", "VARCHAR", "NCHAR", "NVARCHAR", "SHORTTEXT", "ALPHANUM"}

STRING_METRIC_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "null_count": {
        "label": "Null Count",
        "purpose": "Missing values introduced in load.",
        "method": "row_count - COUNT(col)",
    },
    "blank_count": {
        "label": "Blank Count",
        "purpose": "Empty-after-trim values, distinct from NULL.",
        "method": "COUNT WHERE TRIM(col) = ''",
    },
    "distinct_count": {
        "label": "Distinct Count",
        "purpose": "Cardinality check — truncation/dedup issues.",
        "method": "COUNT(DISTINCT col)",
    },
    "avg_length": {
        "label": "Average Length",
        "purpose": "Typical value length drift (e.g. truncation).",
        "method": "AVG(LENGTH(col))",
    },
    "max_length": {
        "label": "Max Length",
        "purpose": "Longest value — truncation risk vs target column width.",
        "method": "MAX(LENGTH(col))",
    },
    "min_length": {
        "label": "Min Length",
        "purpose": "Shortest value.",
        "method": "MIN(LENGTH(col))",
    },
    "special_char_count": {
        "label": "Special Character Count",
        "purpose": "Values containing a non-alphanumeric, non-space character.",
        "method": r"col LIKE_REGEXPR '[^A-Za-z0-9\s]'",
    },
    "numeric_only_count": {
        "label": "Numeric-only Count",
        "purpose": "Values that are entirely digits — possible type mismatch.",
        "method": "col LIKE_REGEXPR '^[0-9]+$'",
    },
    "alphabetic_only_count": {
        "label": "Alphabetic-only Count",
        "purpose": "Values that are entirely letters.",
        "method": "col LIKE_REGEXPR '^[A-Za-z]+$'",
    },
    "mixed_count": {
        "label": "Mixed Count",
        "purpose": "Values containing both letters and digits.",
        "method": "col LIKE_REGEXPR '[A-Za-z]' AND col LIKE_REGEXPR '[0-9]'",
    },
    "uppercase_pct": {
        "label": "Uppercase %",
        "purpose": "Share of non-null values that are fully uppercase.",
        "method": "COUNT(col = UPPER(col)) / COUNT(col) * 100",
    },
    "lowercase_pct": {
        "label": "Lowercase %",
        "purpose": "Share of non-null values that are fully lowercase.",
        "method": "COUNT(col = LOWER(col)) / COUNT(col) * 100",
    },
    "leading_space_count": {
        "label": "Leading Space Count",
        "purpose": "Values with leading whitespace — trim/load hygiene.",
        "method": "col LIKE ' %'",
    },
    "trailing_space_count": {
        "label": "Trailing Space Count",
        "purpose": "Values with trailing whitespace — trim/load hygiene.",
        "method": "col LIKE '% '",
    },
}

# {c} is the quoted column. "upper_count"/"lower_count" are intermediate raw
# counts — uppercase_pct/lowercase_pct are derived from them in Python
# (avoids a SQL division-by-zero when a column has zero non-null values).
_STRING_AGG_SQL_TEMPLATES: Dict[str, str] = {
    "non_null_count": "COUNT({c})",
    "distinct_count": "COUNT(DISTINCT {c})",
    "avg_length": "AVG(LENGTH({c}))",
    "max_length": "MAX(LENGTH({c}))",
    "min_length": "MIN(LENGTH({c}))",
    "blank_count": "SUM(CASE WHEN {c} IS NOT NULL AND TRIM({c}) = '' THEN 1 ELSE 0 END)",
    "special_char_count": r"SUM(CASE WHEN {c} LIKE_REGEXPR '[^A-Za-z0-9\s]' THEN 1 ELSE 0 END)",
    "numeric_only_count": "SUM(CASE WHEN {c} LIKE_REGEXPR '^[0-9]+$' THEN 1 ELSE 0 END)",
    "alphabetic_only_count": "SUM(CASE WHEN {c} LIKE_REGEXPR '^[A-Za-z]+$' THEN 1 ELSE 0 END)",
    "mixed_count": (
        "SUM(CASE WHEN {c} LIKE_REGEXPR '[A-Za-z]' AND {c} LIKE_REGEXPR '[0-9]' "
        "THEN 1 ELSE 0 END)"
    ),
    "upper_count": "SUM(CASE WHEN {c} LIKE_REGEXPR '[A-Za-z]' AND {c} = UPPER({c}) THEN 1 ELSE 0 END)",
    "lower_count": "SUM(CASE WHEN {c} LIKE_REGEXPR '[A-Za-z]' AND {c} = LOWER({c}) THEN 1 ELSE 0 END)",
    "leading_space_count": "SUM(CASE WHEN {c} LIKE ' %' THEN 1 ELSE 0 END)",
    "trailing_space_count": "SUM(CASE WHEN {c} LIKE '% ' THEN 1 ELSE 0 END)",
}
_STRING_FLOAT_TOLERANT_FIELDS = {"avg_length", "uppercase_pct", "lowercase_pct"}

# The 6 character-class metrics all use LIKE_REGEXPR, evaluated row-by-row —
# measured as the dominant cost of Layer 3 on wide/large tables (a single
# regex-heavy merged query can take 30-90s+ on a ~100k-row table with a
# dozen+ string columns, vs <1s for the plain aggregates). Optional, toggled
# via the "Include string character-class metrics" checkbox in the UI.
# Two views on the same concept: raw SQL template field names (used to trim
# the SELECT list) vs. exposed metric_definitions keys (used to trim the
# comparison/report output) — upper_count/lower_count are intermediate SQL
# fields that never appear as their own metric row (see uppercase_pct/
# lowercase_pct in STRING_METRIC_DEFINITIONS above).
_EXPENSIVE_STRING_SQL_FIELDS = {
    "special_char_count",
    "numeric_only_count",
    "alphabetic_only_count",
    "mixed_count",
    "upper_count",
    "lower_count",
}
_EXPENSIVE_STRING_METRIC_FIELDS = {
    "special_char_count",
    "numeric_only_count",
    "alphabetic_only_count",
    "mixed_count",
    "uppercase_pct",
    "lowercase_pct",
}

# ---------------------------------------------------------------------------
# Date columns
# ---------------------------------------------------------------------------

# Reuses DATE_LIKE_DATATYPES, defined in validation.key_date_resolution.

DATE_METRIC_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "null_count": {
        "label": "Missing Dates",
        "purpose": "NULL date values.",
        "method": "row_count - COUNT(col)",
    },
    "min_date": {
        "label": "Min Date",
        "purpose": "Earliest value — truncated history check.",
        "method": "MIN(col)",
    },
    "max_date": {
        "label": "Max Date",
        "purpose": "Latest value — freshness check.",
        "method": "MAX(col)",
    },
    "invalid_dates": {
        "label": "Invalid Dates",
        "purpose": "Sentinel/placeholder dates outside a plausible year 1901-2200 range.",
        "method": "YEAR(col) < 1901 OR YEAR(col) > 2200",
    },
    "future_dates": {
        "label": "Future Dates",
        "purpose": "Dates after today — possible load/timezone error.",
        "method": "col > CURRENT_DATE",
    },
    "past_threshold_dates": {
        "label": "Past Threshold Dates",
        "purpose": "Dates before 1970-01-01 (fixed threshold) — possible epoch/default-value bug.",
        "method": "col < DATE '1970-01-01'",
    },
    "weekend_count": {
        "label": "Weekend Count",
        "purpose": "Dates falling on Saturday/Sunday.",
        "method": "WEEKDAY(col) IN (5, 6)",
    },
}

_DATE_AGG_SQL_TEMPLATES: Dict[str, str] = {
    "non_null_count": "COUNT({c})",
    "min_date": "MIN({c})",
    "max_date": "MAX({c})",
    "invalid_dates": "SUM(CASE WHEN YEAR({c}) < 1901 OR YEAR({c}) > 2200 THEN 1 ELSE 0 END)",
    "future_dates": "SUM(CASE WHEN {c} > CURRENT_DATE THEN 1 ELSE 0 END)",
    "past_threshold_dates": "SUM(CASE WHEN {c} < '1970-01-01' THEN 1 ELSE 0 END)",
    "weekend_count": "SUM(CASE WHEN WEEKDAY({c}) IN (5, 6) THEN 1 ELSE 0 END)",
}

# ---------------------------------------------------------------------------
# Boolean columns
# ---------------------------------------------------------------------------

BOOLEAN_DATATYPES = {"BOOLEAN"}

BOOLEAN_METRIC_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "true_count": {
        "label": "True Count",
        "purpose": "Values equal to TRUE.",
        "method": "SUM(CASE WHEN col = TRUE THEN 1 ELSE 0 END)",
    },
    "false_count": {
        "label": "False Count",
        "purpose": "Values equal to FALSE.",
        "method": "SUM(CASE WHEN col = FALSE THEN 1 ELSE 0 END)",
    },
    "null_count": {
        "label": "Null Count",
        "purpose": "NULL boolean values.",
        "method": "row_count - true_count - false_count",
    },
}

_BOOLEAN_AGG_SQL_TEMPLATES: Dict[str, str] = {
    "true_count": "SUM(CASE WHEN {c} = TRUE THEN 1 ELSE 0 END)",
    "false_count": "SUM(CASE WHEN {c} = FALSE THEN 1 ELSE 0 END)",
}
