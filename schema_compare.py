"""
schema_compare.py
==================

Pure, side-effect-free schema comparison logic.

The single public entry point :func:`compare_schema` takes the metadata and
primary keys of a *source* and a *target* table and produces a structured,
JSON-serialisable comparison report describing every kind of difference the
tool is able to detect.

Because this module performs no I/O, it is trivially unit-testable.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from metadata import TableMetadata

logger = logging.getLogger(__name__)

# A comparison report is a plain dictionary that serialises cleanly to JSON.
ComparisonReport = Dict[str, Any]


def compare_schema(
    source_metadata: TableMetadata,
    target_metadata: TableMetadata,
    source_pk: List[str],
    target_pk: List[str],
) -> ComparisonReport:
    """Compare two table schemas and return a structured difference report.

    The comparison treats ``source`` as the reference ("expected") schema and
    ``target`` as the schema under test ("actual"). Differences are reported
    from that perspective:

        * ``missing_columns``  - present in source, absent from target.
        * ``extra_columns``    - present in target, absent from source.

    For every column common to both tables the following attributes are
    compared: datatype, length, precision, scale, nullability, default value
    and ordinal position (column order).

    Args:
        source_metadata: Column metadata for the source table.
        target_metadata: Column metadata for the target table.
        source_pk: Sorted primary key columns of the source table.
        target_pk: Sorted primary key columns of the target table.

    Returns:
        A JSON-serialisable :class:`ComparisonReport`.
    """
    logger.info("Comparing source and target schemas.")

    source_columns = set(source_metadata)
    target_columns = set(target_metadata)

    report: ComparisonReport = {
        "missing_columns": sorted(source_columns - target_columns),
        "extra_columns": sorted(target_columns - source_columns),
        "datatype_difference": [],
        "length_difference": [],
        "precision_difference": [],
        "scale_difference": [],
        "nullable_difference": [],
        "default_difference": [],
        "column_order_difference": [],
        "primary_key_difference": sorted(source_pk) != sorted(target_pk),
    }

    # Attribute-level comparison for columns present in both tables.
    common_columns = sorted(source_columns & target_columns)
    for column in common_columns:
        src = source_metadata[column]
        tgt = target_metadata[column]

        _compare_attribute(report, "datatype_difference", column, src, tgt, "datatype")
        _compare_attribute(report, "length_difference", column, src, tgt, "length")
        _compare_attribute(
            report, "precision_difference", column, src, tgt, "precision"
        )
        _compare_attribute(report, "scale_difference", column, src, tgt, "scale")
        _compare_attribute(report, "nullable_difference", column, src, tgt, "nullable")
        _compare_attribute(report, "default_difference", column, src, tgt, "default")
        _compare_attribute(
            report, "column_order_difference", column, src, tgt, "position"
        )

    # Attach primary-key detail alongside the boolean flag for readability.
    if report["primary_key_difference"]:
        report["primary_key_detail"] = {
            "source_primary_keys": sorted(source_pk),
            "target_primary_keys": sorted(target_pk),
        }

    logger.info(
        "Schema comparison complete: %d missing, %d extra, PK differs=%s.",
        len(report["missing_columns"]),
        len(report["extra_columns"]),
        report["primary_key_difference"],
    )
    return report


def _compare_attribute(
    report: ComparisonReport,
    report_key: str,
    column: str,
    source: Dict[str, Any],
    target: Dict[str, Any],
    attribute: str,
) -> None:
    """Append a difference entry if ``attribute`` differs between the columns.

    Args:
        report: The report being built (mutated in place).
        report_key: The report list to append to (e.g. ``"length_difference"``).
        column: The column name being compared.
        source: Source column attribute dictionary.
        target: Target column attribute dictionary.
        attribute: The attribute key to compare (e.g. ``"datatype"``).
    """
    source_value = source.get(attribute)
    target_value = target.get(attribute)

    if source_value != target_value:
        report[report_key].append(
            {
                "column": column,
                "source": source_value,
                "target": target_value,
            }
        )


def is_schema_identical(report: ComparisonReport) -> bool:
    """Return ``True`` if the report contains no differences at all.

    Useful for callers that want a quick pass/fail signal without inspecting
    every individual list.
    """
    list_keys = (
        "missing_columns",
        "extra_columns",
        "datatype_difference",
        "length_difference",
        "precision_difference",
        "scale_difference",
        "nullable_difference",
        "default_difference",
        "column_order_difference",
    )
    if any(report.get(key) for key in list_keys):
        return False
    return not report.get("primary_key_difference", False)
