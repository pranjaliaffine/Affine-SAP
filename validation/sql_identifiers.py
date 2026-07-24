"""validation.sql_identifiers — SQL-injection-safe identifier quoting.

A strict whitelist regex (letters/digits/underscore only) gates every schema,
table, and column name before it's interpolated into SQL text anywhere in
this package.
"""

from __future__ import annotations

import re

from validation.errors import TableValidationError

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _assert_identifier(name: str, label: str) -> None:
    if not _IDENTIFIER_RE.match(name):
        raise TableValidationError(
            f"Invalid {label} '{name}': only letters, digits, and underscore "
            "are allowed."
        )


def _quote_ident(name: str) -> str:
    _assert_identifier(name, "identifier")
    return f'"{name}"'


def _qualified_name(schema: str, table: str) -> str:
    _assert_identifier(schema, "schema")
    _assert_identifier(table, "table")
    return f"{_quote_ident(schema)}.{_quote_ident(table)}"
