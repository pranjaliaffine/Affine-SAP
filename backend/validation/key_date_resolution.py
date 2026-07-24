"""validation.key_date_resolution — key/date column resolution and the
per-type column-selector helpers shared across Layer 2 and Layer 3.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config import TableValidationConfig
from metadata import TableMetadata
from validation.errors import TableValidationError
from validation.metric_definitions import (
    BOOLEAN_DATATYPES,
    NUMERIC_DATATYPES,
    STRING_DATATYPES,
)
from validation.sql_identifiers import _assert_identifier

logger = logging.getLogger(__name__)


def resolve_key_columns(
    configured: Optional[str],
    primary_keys: Sequence[str],
) -> List[str]:
    """Resolve business/primary key columns for row-level checks."""
    if configured and configured.strip():
        columns = [c.strip() for c in configured.split(",") if c.strip()]
        for col in columns:
            _assert_identifier(col, "VALIDATION_KEY_COLUMNS")
        return columns
    if primary_keys:
        return list(primary_keys)
    return []


def _keys_present_on_both(
    key_columns: Sequence[str],
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
) -> List[str]:
    """Return key columns that exist on both source and target metadata."""
    return [
        col
        for col in key_columns
        if col in source_metadata and col in target_metadata
    ]


def _primary_keys_usable_on_both(
    source_pk: Sequence[str],
    target_pk: Sequence[str],
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
) -> List[str]:
    """Pick primary-key columns usable for cross-table key SQL."""
    if source_pk and all(c in source_metadata and c in target_metadata for c in source_pk):
        return list(source_pk)
    if target_pk and all(c in source_metadata and c in target_metadata for c in target_pk):
        return list(target_pk)
    return []


def resolve_diff_key_columns(
    validation: TableValidationConfig,
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
    source_pk: Sequence[str],
    target_pk: Sequence[str],
) -> Tuple[List[str], Optional[str]]:
    """Resolve key columns for table-level metrics with metadata checks.

    Uses configured ``VALIDATION_KEY_COLUMNS`` when every named column exists on
    both tables. If configured keys are missing, falls back to primary keys when
    those are usable on both sides. Otherwise raises :class:`TableValidationError`
    with an actionable message (avoids invalid-column SQL errors).
    """
    configured = resolve_key_columns(validation.key_columns, ())
    note: Optional[str] = None

    if configured:
        usable = _keys_present_on_both(configured, source_metadata, target_metadata)
        if usable:
            return usable, note

        pk_keys = _primary_keys_usable_on_both(
            source_pk, target_pk, source_metadata, target_metadata
        )
        if pk_keys:
            note = (
                f"Configured key column(s) {configured} are not present on both "
                f"tables; using primary key column(s) {pk_keys} instead."
            )
            logger.warning(note)
            return pk_keys, note

        missing_src = [c for c in configured if c not in source_metadata]
        missing_tgt = [c for c in configured if c not in target_metadata]
        raise TableValidationError(
            "Primary/business key columns are invalid for these tables. "
            f"Configured: {configured}. "
            f"Missing on source: {missing_src or 'none'}. "
            f"Missing on target: {missing_tgt or 'none'}. "
            "Update Primary / business key columns in the UI (or set a primary key "
            "in HANA)."
        )

    pk_keys = _primary_keys_usable_on_both(
        source_pk, target_pk, source_metadata, target_metadata
    )
    if pk_keys:
        return pk_keys, note

    return [], note


DATE_LIKE_DATATYPES = {"DATE", "TIME", "SECONDDATE", "TIMESTAMP", "LONGDATE"}

# HANA rejects a PRIMARY KEY (or join-key) constraint on these types outright
# (LOB and spatial types) — used to filter the key-column suggestion so the
# UI only offers columns that can actually be used as a key.
NOT_KEY_ELIGIBLE_DATATYPES = {
    "BLOB",
    "CLOB",
    "NCLOB",
    "TEXT",
    "BINTEXT",
    "ARRAY",
    "ST_GEOMETRY",
    "ST_POINT",
    "REAL_VECTOR",
}


def _position(metadata: TableMetadata, column: str) -> int:
    """Catalog column position, defaulting to 0 when unknown."""
    return metadata[column].get("position") or 0


def _datatype(metadata: TableMetadata, column: str) -> str:
    """Catalog datatype for a column, uppercased for case-insensitive checks."""
    return (metadata[column].get("datatype") or "").upper()


def _columns_by_position(metadata: TableMetadata) -> List[str]:
    """Column names in schema position order."""
    return sorted(metadata, key=lambda c: _position(metadata, c))


def infer_date_column(metadata: TableMetadata) -> Optional[str]:
    """Pick the first DATE / TIMESTAMP column for min/max date checks."""
    for name in _columns_by_position(metadata):
        if _datatype(metadata, name) in DATE_LIKE_DATATYPES:
            return name
    return None


def resolve_date_columns(configured: Optional[str], metadata: TableMetadata) -> List[str]:
    """Resolve one or more date columns for min/max range checks.

    Restricted to columns that actually exist on THIS table — a date column
    picked from the source table's catalog (see suggest_validation_columns,
    which no longer requires it to exist on target) may legitimately be
    absent here, so it's silently dropped rather than building SQL that
    HANA would reject with "invalid column name".
    """
    if configured and configured.strip():
        requested = [c.strip() for c in configured.split(",") if c.strip()]
        return [c for c in requested if c in metadata]
    inferred = infer_date_column(metadata)
    return [inferred] if inferred else []


def suggest_validation_columns(
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
    source_pk: Sequence[str],
    target_pk: Sequence[str],
) -> Dict[str, Any]:
    """Suggest key/date columns for the UI from catalog metadata (no LLM call).

    Only columns present on BOTH tables are offered — anything else would
    build invalid SQL (see :func:`resolve_diff_key_columns`). Primary keys and
    DATE/TIMESTAMP-typed columns are unambiguous signals already sitting in
    the catalog, so a deterministic lookup is faster and more reliable here
    than an LLM guess.
    """
    common_columns = sorted(
        set(source_metadata) & set(target_metadata),
        key=lambda c: _position(source_metadata, c),
    )

    suggested_keys = _primary_keys_usable_on_both(
        source_pk, target_pk, source_metadata, target_metadata
    )

    # Date columns are sourced from the SOURCE table only — the date-range
    # metric is computed independently per side (see collect_table_metrics),
    # so a date column doesn't need to exist on target to be offered here.
    source_date_columns = [
        col for col in _columns_by_position(source_metadata)
        if _datatype(source_metadata, col) in DATE_LIKE_DATATYPES
    ]
    suggested_date = source_date_columns[0] if source_date_columns else None

    key_type_eligible_columns = [
        col
        for col in common_columns
        if _datatype(source_metadata, col) not in NOT_KEY_ELIGIBLE_DATATYPES
        and _datatype(target_metadata, col) not in NOT_KEY_ELIGIBLE_DATATYPES
    ]
    # A primary key column can't hold NULLs — prefer columns that are NOT
    # NULL on both sides. Many real HANA tables don't enforce NOT NULL on
    # their actual business key (it's still nullable in the catalog even
    # though it's never actually null), so this is offered as the preferred
    # list, with `key_type_eligible_columns` as a fallback the UI can use
    # when nothing here qualifies — otherwise a table with zero NOT NULL
    # columns would have no way to pick a key column at all.
    key_eligible_columns = [
        col
        for col in key_type_eligible_columns
        if not source_metadata[col].get("nullable")
        and not target_metadata[col].get("nullable")
    ]

    columns = [
        {
            "name": col,
            "datatype": source_metadata[col].get("datatype"),
            "is_source_primary_key": col in source_pk,
            "is_target_primary_key": col in target_pk,
            "is_key_eligible": col in key_eligible_columns,
            "is_nullable": bool(
                source_metadata[col].get("nullable") or target_metadata[col].get("nullable")
            ),
        }
        for col in common_columns
    ]

    return {
        "columns": columns,
        "suggested_key_columns": suggested_keys,
        "suggested_date_column": suggested_date,
        "source_date_columns": source_date_columns,
        "key_type_eligible_columns": key_type_eligible_columns,
        "key_eligible_columns": key_eligible_columns,
    }


def _numeric_columns(metadata: TableMetadata) -> List[str]:
    """Columns whose catalog datatype is numeric, in schema position order.

    Columns holding numeric-*looking* impurities under a text type (e.g. a
    DECIMAL column loaded as NVARCHAR because it contains "N/A"/"unknown")
    are intentionally excluded — column-level aggregation is for genuinely
    numeric columns only.
    """
    return [
        name
        for name in _columns_by_position(metadata)
        if _datatype(metadata, name) in NUMERIC_DATATYPES
    ]


def _string_columns(metadata: TableMetadata) -> List[str]:
    """Columns whose catalog datatype is a plain string type (excludes LOB
    types like CLOB/NCLOB/TEXT, which don't support LENGTH/regex cheaply)."""
    return [
        name
        for name in _columns_by_position(metadata)
        if _datatype(metadata, name) in STRING_DATATYPES
    ]


def _date_columns(metadata: TableMetadata) -> List[str]:
    """Every date/timestamp-typed column, for automatic Layer 3 profiling —
    distinct from resolve_date_columns, which resolves the user-selected
    Layer 2 date column(s)."""
    return [
        name
        for name in _columns_by_position(metadata)
        if _datatype(metadata, name) in DATE_LIKE_DATATYPES
    ]


def _boolean_columns(metadata: TableMetadata) -> List[str]:
    """Columns whose catalog datatype is BOOLEAN."""
    return [
        name
        for name in _columns_by_position(metadata)
        if _datatype(metadata, name) in BOOLEAN_DATATYPES
    ]


def infer_load_timestamp_column(metadata: TableMetadata) -> Optional[str]:
    """Guess a load/audit timestamp column from common naming patterns."""
    patterns = (
        "LOAD_TS",
        "LOAD_TIMESTAMP",
        "LOAD_DATE",
        "LAST_UPDATED",
        "UPDATED_AT",
        "UPDATE_TS",
        "CREATED_AT",
        "CREATE_TS",
        "ETL_TIMESTAMP",
        "DW_TIMESTAMP",
    )
    upper_map = {k.upper(): k for k in metadata}
    for pattern in patterns:
        if pattern in upper_map:
            return upper_map[pattern]
    for name in metadata:
        upper = name.upper()
        if "LOAD" in upper and any(t in upper for t in ("TS", "TIME", "DATE")):
            return name
    return None
