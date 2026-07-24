"""
metadata.py
===========

Schema metadata extraction utilities for SAP HANA.

Two pieces of catalog information are extracted per table:

    1. Column metadata - from ``SYS.TABLE_COLUMNS``.
    2. Primary key columns - from ``SYS.CONSTRAINTS``.

Both functions accept an open ``hdbcli`` connection and use parameterised
queries (never string interpolation) to protect against SQL injection.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from hdbcli import dbapi

logger = logging.getLogger(__name__)

# Type alias describing the metadata structure produced for a single table.
# Shape: {column_name: {position, datatype, length, precision, scale,
#                        nullable, default}}
TableMetadata = Dict[str, Dict[str, Any]]


class MetadataError(Exception):
    """Raised when table metadata cannot be extracted."""


# ---------------------------------------------------------------------------
# Column metadata
# ---------------------------------------------------------------------------
_TABLE_COLUMNS_SQL = """
    SELECT
        COLUMN_NAME,
        POSITION,
        DATA_TYPE_NAME,
        LENGTH,
        SCALE,
        IS_NULLABLE,
        DEFAULT_VALUE
    FROM SYS.TABLE_COLUMNS
    WHERE SCHEMA_NAME = ?
      AND TABLE_NAME = ?
    ORDER BY POSITION
"""


def get_table_metadata(
    connection: dbapi.Connection,
    schema_name: str,
    table_name: str,
) -> TableMetadata:
    """Extract column-level metadata for a single table.

    Queries ``SYS.TABLE_COLUMNS`` and returns a dictionary keyed by column
    name. Note that in SAP HANA the ``LENGTH`` column already carries the
    numeric *precision* for DECIMAL-style types, so we expose it as both
    ``length`` and ``precision`` to satisfy downstream comparisons.

    Args:
        connection: An open SAP HANA connection.
        schema_name: The schema that owns the table.
        table_name: The table name.

    Returns:
        A mapping of ``column_name -> {position, datatype, length,
        precision, scale, nullable, default}``.

    Raises:
        MetadataError: If the query fails or the table has no columns
            (which usually means it does not exist / is not visible).
    """
    logger.info("Fetching column metadata for %s.%s", schema_name, table_name)
    metadata: TableMetadata = {}

    try:
        with connection.cursor() as cursor:
            cursor.execute(_TABLE_COLUMNS_SQL, (schema_name, table_name))
            rows = cursor.fetchall()
    except dbapi.Error as exc:
        message = f"Failed to read metadata for {schema_name}.{table_name}: {exc}"
        logger.error(message)
        raise MetadataError(message) from exc

    for row in rows:
        (
            column_name,
            position,
            data_type_name,
            length,
            scale,
            is_nullable,
            default_value,
        ) = row

        metadata[str(column_name)] = {
            "position": int(position) if position is not None else None,
            "datatype": str(data_type_name) if data_type_name is not None else None,
            "length": int(length) if length is not None else None,
            # SAP HANA stores precision in the LENGTH column for numeric types.
            "precision": int(length) if length is not None else None,
            "scale": int(scale) if scale is not None else None,
            "nullable": _to_bool(is_nullable),
            "default": None if default_value is None else str(default_value),
        }

    if not metadata:
        message = (
            f"No columns found for {schema_name}.{table_name}. "
            "The table may not exist or is not visible to this user."
        )
        logger.warning(message)
        raise MetadataError(message)

    logger.info(
        "Retrieved %d columns for %s.%s", len(metadata), schema_name, table_name
    )
    return metadata


# ---------------------------------------------------------------------------
# Primary keys
# ---------------------------------------------------------------------------
_PRIMARY_KEY_SQL = """
    SELECT COLUMN_NAME
    FROM SYS.CONSTRAINTS
    WHERE SCHEMA_NAME = ?
      AND TABLE_NAME = ?
      AND IS_PRIMARY_KEY = 'TRUE'
    ORDER BY COLUMN_NAME
"""


def get_primary_keys(
    connection: dbapi.Connection,
    schema_name: str,
    table_name: str,
) -> List[str]:
    """Return the sorted list of primary key columns for a table.

    Uses the SAP HANA system catalog view ``SYS.CONSTRAINTS`` where primary
    key columns are flagged via ``IS_PRIMARY_KEY = 'TRUE'``.

    Args:
        connection: An open SAP HANA connection.
        schema_name: The schema that owns the table.
        table_name: The table name.

    Returns:
        A sorted list of primary key column names (possibly empty).

    Raises:
        MetadataError: If the catalog query fails.
    """
    logger.info("Fetching primary keys for %s.%s", schema_name, table_name)

    try:
        with connection.cursor() as cursor:
            cursor.execute(_PRIMARY_KEY_SQL, (schema_name, table_name))
            rows = cursor.fetchall()
    except dbapi.Error as exc:
        message = f"Failed to read primary keys for {schema_name}.{table_name}: {exc}"
        logger.error(message)
        raise MetadataError(message) from exc

    primary_keys = sorted(str(row[0]) for row in rows)
    logger.info(
        "Found %d primary key column(s) for %s.%s: %s",
        len(primary_keys),
        schema_name,
        table_name,
        primary_keys,
    )
    return primary_keys


# ---------------------------------------------------------------------------
# Schema / table catalog (for UI dropdowns)
# ---------------------------------------------------------------------------
_SCHEMAS_SQL = """
    SELECT DISTINCT SCHEMA_NAME
    FROM SYS.TABLES
    WHERE SCHEMA_NAME IS NOT NULL
    ORDER BY SCHEMA_NAME
"""

_TABLES_SQL = """
    SELECT TABLE_NAME
    FROM SYS.TABLES
    WHERE SCHEMA_NAME = ?
    ORDER BY TABLE_NAME
"""


def list_schemas(connection: dbapi.Connection) -> List[str]:
    """Return schema names that contain at least one table.

    Args:
        connection: An open SAP HANA connection.

    Returns:
        Sorted schema names visible to the connected user.

    Raises:
        MetadataError: If the catalog query fails.
    """
    logger.info("Listing schemas from SYS.TABLES")
    try:
        with connection.cursor() as cursor:
            cursor.execute(_SCHEMAS_SQL)
            rows = cursor.fetchall()
    except dbapi.Error as exc:
        message = f"Failed to list schemas: {exc}"
        logger.error(message)
        raise MetadataError(message) from exc

    schemas = [str(row[0]) for row in rows if row and row[0]]
    logger.info("Found %d schemas", len(schemas))
    return schemas


def list_tables(connection: dbapi.Connection, schema_name: str) -> List[str]:
    """Return table names in ``schema_name``.

    Args:
        connection: An open SAP HANA connection.
        schema_name: Schema to list tables for.

    Returns:
        Sorted table names in the schema.

    Raises:
        MetadataError: If the catalog query fails.
    """
    schema = schema_name.strip()
    if not schema:
        return []

    logger.info("Listing tables for schema %s", schema)
    try:
        with connection.cursor() as cursor:
            cursor.execute(_TABLES_SQL, (schema,))
            rows = cursor.fetchall()
    except dbapi.Error as exc:
        message = f"Failed to list tables for schema '{schema}': {exc}"
        logger.error(message)
        raise MetadataError(message) from exc

    tables = [str(row[0]) for row in rows if row and row[0]]
    logger.info("Found %d tables in %s", len(tables), schema)
    return tables


def _to_bool(value: Any) -> bool:
    """Normalise SAP HANA's textual boolean flags into a Python ``bool``.

    ``IS_NULLABLE`` is returned as ``'TRUE'`` / ``'FALSE'`` (or occasionally
    ``'YES'`` / ``'NO'``) depending on version. This helper handles all
    common representations.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().upper() in {"TRUE", "YES", "Y", "1"}
