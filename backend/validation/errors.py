"""validation.errors — shared exception type for the validation package."""

from __future__ import annotations


class TableValidationError(Exception):
    """Raised when table-level validation queries fail."""
