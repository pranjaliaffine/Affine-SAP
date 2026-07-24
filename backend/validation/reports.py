"""validation.reports — thin CLI-facing combiner of Layer 2 + Layer 3
reports. The REST API (api.py) fetches these layers separately/lazily; this
combined report is used by the ``main.py`` CLI entrypoint only.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from hdbcli import dbapi

from config import TableRef, TableValidationConfig
from metadata import TableMetadata
from validation.column_level import build_column_level_report
from validation.table_level import build_table_level_report


def build_table_validation_report(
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
    """Collect direct-SQL metrics on both tables and return a structured report.

    When ``timings`` is given, each HANA round-trip is recorded into it under
    a descriptive key (e.g. ``"table_metrics_source"``) so a slow run can be
    diagnosed step-by-step instead of as one opaque wait.
    """
    if timings is None:
        timings = {}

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
    table_level_validation["column_level_validation"] = build_column_level_report(
        connection, source, target, source_metadata, target_metadata, timings=timings
    )
    return table_level_validation
