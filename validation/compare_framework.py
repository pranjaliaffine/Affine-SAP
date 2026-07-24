"""validation.compare_framework — generic source/target comparison and
report-row building, shared by Layer 2 (table_level) and Layer 3
(column_level).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence


def _none_result(name: str) -> Dict[str, Any]:
    """Shared "both sides missing" shape for the numeric compare helpers."""
    return {"source": None, "target": None, "delta": None, "match": None, "metric": name}


def _compare_type_metric(
    source: Any, target: Any, name: str, float_tolerant_fields: Any = frozenset()
) -> Dict[str, Any]:
    """Compare one column-level aggregate value for any column type.

    Unlike :func:`_compare_numeric` (used for whole-table integer metrics),
    this does NOT cast through ``int`` — column aggregates like ``avg``,
    ``stddev``, ``variance``, and ``median`` are inherently fractional, and
    truncating them to int before comparing would silently mask real drift
    (e.g. avg 10.7 vs 10.3 would both truncate to 10 and wrongly "match").

    ``float_tolerant_fields`` names fields where two independent runs over
    identical data can differ by floating-point noise (non-associative
    summation order isn't guaranteed by the database) — those are compared
    with a tolerance instead of exact equality, so that noise isn't flagged
    as a mismatch even when source and target are truly identical.
    """
    if source is None and target is None:
        return _none_result(name)

    delta = None
    if source is not None and target is not None:
        try:
            delta = float(target) - float(source)
        except (TypeError, ValueError):
            delta = None

    if name in float_tolerant_fields and delta is not None:
        match = math.isclose(float(source), float(target), rel_tol=1e-9, abs_tol=1e-9)
    else:
        match = source == target

    return {"source": source, "target": target, "delta": delta, "match": match, "metric": name}


def compare_type_aggregates(
    source_result: Dict[str, Any],
    target_result: Dict[str, Any],
    fields: Sequence[str],
    float_tolerant_fields: Any = frozenset(),
) -> Dict[str, Any]:
    """Compare per-column aggregates between source and target, for one
    column type (numeric/string/date/boolean — whichever ``fields`` names).

    Columns present in only one side are reported with a note instead of a
    comparison entry, mirroring how table-level metrics handle missing keys.
    """
    source_columns = source_result.get("columns", {})
    target_columns = target_result.get("columns", {})

    comparison: Dict[str, Any] = {}
    for col in sorted(set(source_columns) | set(target_columns)):
        if col not in source_columns:
            comparison[col] = {"note": "Column only present on target."}
            continue
        if col not in target_columns:
            comparison[col] = {"note": "Column only present on source."}
            continue
        src, tgt = source_columns[col], target_columns[col]
        comparison[col] = {
            field: _compare_type_metric(src.get(field), tgt.get(field), field, float_tolerant_fields)
            for field in fields
        }

    return comparison


def build_type_report_rows(
    comparison: Dict[str, Any],
    metric_definitions: Dict[str, Dict[str, str]],
    column_type: str,
) -> List[Dict[str, Any]]:
    """Flatten one column type's per-column comparisons into report rows."""
    rows: List[Dict[str, Any]] = []
    for column, entry in comparison.items():
        if "note" in entry:
            rows.append(
                {
                    "column": column,
                    "column_type": column_type,
                    "metric": None,
                    "metric_key": None,
                    "purpose": None,
                    "source": None,
                    "target": None,
                    "delta": None,
                    "match": None,
                    "note": entry["note"],
                }
            )
            continue
        for metric_key, cmp_entry in entry.items():
            defn = metric_definitions.get(metric_key, {})
            rows.append(
                {
                    "column": column,
                    "column_type": column_type,
                    "metric": defn.get("label", metric_key),
                    "metric_key": metric_key,
                    "purpose": defn.get("purpose"),
                    "source": cmp_entry.get("source"),
                    "target": cmp_entry.get("target"),
                    "delta": cmp_entry.get("delta"),
                    "match": cmp_entry.get("match"),
                    "note": None,
                }
            )
    return rows


def _compare_numeric(source: Any, target: Any, name: str) -> Dict[str, Any]:
    """Compare one whole-table integer metric (row_count, duplicate_count, ...).

    Casts through ``int`` — safe here since these are always counts, unlike
    :func:`_compare_type_metric`'s fractional column aggregates.
    """
    if source is None and target is None:
        return _none_result(name)
    try:
        s = int(source) if source is not None else None
        t = int(target) if target is not None else None
    except (TypeError, ValueError):
        s, t = source, target
    delta = None
    match = s == t
    if s is not None and t is not None and isinstance(s, int) and isinstance(t, int):
        delta = t - s
    return {"source": s, "target": t, "delta": delta, "match": match, "metric": name}


def _compare_pair(source: Any, target: Any) -> Dict[str, Any]:
    return {
        "source": source,
        "target": target,
        "match": source == target if source is not None or target is not None else None,
    }


def _compare_date_bound(
    source_ranges: Dict[str, Dict[str, Any]],
    target_ranges: Dict[str, Dict[str, Any]],
    column: str,
    bound: str,
) -> Dict[str, Any]:
    """Compare one min/max bound for a date column that may only exist on
    one side (date columns are no longer required to exist on both tables —
    see resolve_date_columns)."""
    src_present = column in source_ranges
    tgt_present = column in target_ranges
    src_val = source_ranges.get(column, {}).get(bound)
    tgt_val = target_ranges.get(column, {}).get(bound)

    note = None
    if not src_present or not tgt_present:
        missing = [side for side, present in (("source", src_present), ("target", tgt_present)) if not present]
        note = f"Column '{column}' not present on {' and '.join(missing)}."

    return {
        "source": src_val,
        "target": tgt_val,
        "match": (src_val == tgt_val) if (src_present and tgt_present) else None,
        "note": note,
    }
