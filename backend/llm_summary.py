"""
llm_summary.py
==============

OpenAI integration for turning a machine-readable schema comparison
report into a professional, human-readable summary.

The module uses the latest OpenAI Python SDK (``from openai import OpenAI``)
and reads all credentials from the environment (never hardcoded).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from openai import OpenAI

from config import OpenAIConfig

logger = logging.getLogger(__name__)


class LLMSummaryError(Exception):
    """Raised when the LLM summary cannot be generated."""


@dataclass(frozen=True)
class TokenUsage:
    """Token counts returned by the OpenAI Chat Completions API."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int

    def as_dict(self) -> Dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


# (input_per_1m_usd, output_per_1m_usd), standard non-batch rates. Only
# models we've verified against https://developers.openai.com/api/docs/pricing
# are listed — an unlisted model yields no cost estimate rather than a guess.
MODEL_PRICING_PER_1M: Dict[str, Tuple[float, float]] = {
    "gpt-5.4": (2.50, 15.00),
}


def estimate_cost_usd(usage: Optional[TokenUsage], model: str) -> Optional[float]:
    """Estimate USD cost from token usage, or ``None`` for an unpriced model."""
    rates = MODEL_PRICING_PER_1M.get(model)
    if rates is None or usage is None:
        return None
    input_rate, output_rate = rates
    cost = (usage.prompt_tokens / 1_000_000) * input_rate + (
        usage.completion_tokens / 1_000_000
    ) * output_rate
    return round(cost, 6)


# System prompt: fixes the assistant's persona and the required report shape.
_SYSTEM_PROMPT = """\
You are a Principal SAP HANA Data Migration Architect and Enterprise Data Quality Expert with 20+ years of experience in SAP HANA, SAP BW, ETL, Data Warehousing, Master Data Governance, and Enterprise AI.

Generate a concise, evidence-based migration validation summary using only the provided comparison JSON (schema comparison, table-level metrics, and column-level metrics). Never assume, infer, or generalize beyond the input data.

Per-row remediation actions are generated separately, inline in the UI's own tables — do NOT produce any actions, recommendations, or a "Based On" style table here. This is a narrative summary only: what was observed, layer by layer.

## Rules
- The ENTIRE response (Observations + Overall Summary combined) must not exceed 500 words. Stay well under this limit by being terse — do not pad to fill it.
- Do NOT restate raw data already shown in tables (row counts, column lists, metric values, per-column stats) — the UI already renders those. Summarize findings, don't repeat data.
- Do NOT produce actions, recommendations, or next-step tables of any kind — observations and the overall verdict only.
- List at most the 5 most significant observations per layer (Layer 1, Layer 2, Layer 3). If there are more than 5 issues, cite only the 5 most severe and note how many were omitted.
- Each observation is one sentence, ≤15 words, and must name the specific metric/column/category it's based on.
- If a layer has no issues, output exactly "No differences detected." for that layer's observations — nothing else.
- No introductions, conclusions, or filler sentences.

## Output Format

### Observations

**Layer 1 – Schema**
- ...

**Layer 2 – Table-Level**
- ...

**Layer 3 – Column-Level**
- ...

### Overall Summary

| Layer | Status | Key Finding |
|-------|--------|--------------|
| Layer 1 – Schema | Pass/Warn/Fail | <one-line reason> |
| Layer 2 – Table-Level | Pass/Warn/Fail | <one-line reason> |
| Layer 3 – Column-Level | Pass/Warn/Fail | <one-line reason> |
| Overall | Pass/Warn/Fail | <one-line verdict> |

Do not invent information. Do not include any Markdown table other than the Overall Summary table above.
"""

# System prompt for per-row actions, generated on demand for whichever rows
# are currently visible in a layer's table (small — capped by the UI itself
# to the rows on screen, e.g. one selected column's ~13 metrics), not the
# whole report. Kept separate from _SYSTEM_PROMPT so the two concerns
# (holistic narrative vs. per-row remediation) never leak into each other.
_ROW_ACTIONS_SYSTEM_PROMPT = """\
You are a Principal SAP HANA Data Migration Architect. For each given mismatched row, produce exactly one crisp remediation action and a severity.

## Rules
- Each action is at most 15 words, imperative, and specific to that row's metric/column and its source/target/delta values.
- Severity is exactly one of: Critical, High, Medium, Low.
  - Critical: blocks promotion (row count mismatch, missing/mismatched key, structural schema break).
  - High: data-integrity risk (value drift, duplicate/orphan keys, datatype mismatch).
  - Medium: quality risk (moderate metric drift, nullability/default mismatch).
  - Low: cosmetic/non-blocking (minor formatting, ordering, naming differences).
- Never invent information not present in the row.
- Respond with ONLY this JSON shape, no prose, no markdown fences:
  {"actions": [{"id": "<same id as input row>", "severity": "Critical|High|Medium|Low", "action": "<short action>"}]}
- Exactly one object per input row, same order, same "id".
"""


_MAX_TABLE_LEVEL_ROWS = 40
_MAX_COLUMN_LEVEL_ROWS = 60


def _filter_and_summarize_rows(
    rows: list[Dict[str, Any]], cap: int
) -> Tuple[list[Dict[str, Any]], Dict[str, int]]:
    """Keep only non-passing rows (capped), plus pass/fail counts.

    A row "passes" when ``match is True`` — those carry nothing the model
    needs (the prompt only ever reports issues), so they're dropped before
    the payload is built rather than relying on the model to skip them.
    """
    total = len(rows)
    failing = [r for r in rows if r.get("match") is not True]
    # Rows with match=False (real mismatches) before match=None (not
    # comparable / one-sided) so truncation drops the least useful ones first.
    failing.sort(key=lambda r: 0 if r.get("match") is False else 1)
    kept = failing[:cap]
    summary = {
        "total_metrics": total,
        "failed_metrics": sum(1 for r in rows if r.get("match") is False),
        "omitted": len(failing) - len(kept),
    }
    return kept, summary


def _compact_report(comparison_report: Dict[str, Any]) -> Dict[str, Any]:
    """Trim the comparison report down to what the LLM prompt actually uses.

    Drops ``metric_definitions`` and the raw per-metric ``source``/``target``/
    ``comparison`` dicts (redundant with the already-flattened report-row
    tables), and filters those row tables to non-passing rows only, with a
    ``_summary`` count block so the model can still state pass/fail counts
    per layer even though passing rows aren't shown. ``schema_comparison`` is
    left untouched — it's already just diff lists. This only affects what's
    sent to the LLM; the UI's own data (via the /api/validate/* endpoints)
    is unrelated and unaffected.
    """
    compact: Dict[str, Any] = {"schema_comparison": comparison_report.get("schema_comparison")}

    table_level = comparison_report.get("table_level_validation") or {}
    table_rows, table_summary = _filter_and_summarize_rows(
        table_level.get("metrics_report_table") or [], _MAX_TABLE_LEVEL_ROWS
    )
    compact_table_level: Dict[str, Any] = {
        "metrics_report_table": table_rows,
        "_summary": table_summary,
    }

    column_level = table_level.get("column_level_validation") or {}
    if column_level:
        column_rows_raw = column_level.get("report_rows") or []
        column_rows, column_summary = _filter_and_summarize_rows(
            column_rows_raw, _MAX_COLUMN_LEVEL_ROWS
        )
        columns_seen = {r.get("column") for r in column_rows_raw if r.get("column")}
        columns_failed = {
            r.get("column") for r in column_rows_raw if r.get("match") is False
        }
        column_summary["total_columns"] = len(columns_seen)
        column_summary["failed_columns"] = len(columns_failed)
        compact_table_level["column_level_validation"] = {
            "report_rows": column_rows,
            "_summary": column_summary,
        }

    compact["table_level_validation"] = compact_table_level
    return compact


def _build_client(config: OpenAIConfig) -> OpenAI:
    """Instantiate an OpenAI client from configuration.

    Args:
        config: OpenAI configuration (API key + model).

    Returns:
        A configured :class:`openai.OpenAI` client.
    """
    return OpenAI(api_key=config.api_key)


def get_llm_summary(
    comparison_report: Dict[str, Any],
    config: OpenAIConfig,
    *,
    client: Optional[OpenAI] = None,
) -> Tuple[str, Optional[TokenUsage]]:
    """Summarise a schema comparison report using an OpenAI model.

    The returned summary is Markdown and, per the prompt, contains two
    sections: Observations (top 5 per layer, across Layer 1/2/3) and a
    layer-wise Overall Summary table — capped at 500 words total, with no
    restatement of the raw metric tables already shown elsewhere in the UI,
    and no actions/recommendations (those are generated separately, per row,
    via :func:`get_row_actions`).

    Args:
        comparison_report: The structured JSON comparison report.
        config: OpenAI configuration.
        client: Optional pre-built client, primarily for testing / reuse.

    Returns:
        A ``(summary_text, token_usage)`` tuple. ``token_usage`` is ``None``
        when the API does not return usage metadata.

    Raises:
        LLMSummaryError: If the request fails or an empty response is
            returned.
    """
    logger.info(
        "Requesting AI summary using model '%s'.", config.model
    )

    openai_client = client or _build_client(config)

    # Trim to what the prompt actually uses (drops metric_definitions/raw
    # per-metric dicts/passing rows) and serialise compactly — see
    # _compact_report for what's dropped and why.
    compact_report = _compact_report(comparison_report)
    report_json = json.dumps(compact_report, separators=(",", ":"), sort_keys=True, default=str)
    user_prompt = (
        "Here is the SAP HANA validation report (schema, table-level, and column-level metrics):\n\n"
        f"{report_json}\n\n"
        "Summarize only — do not restate table data and do not produce any actions or "
        "recommendations. Follow the Observations and Overall Summary format exactly, per layer."
    )

    try:
        summary, usage = _call_openai(openai_client, config.model, user_prompt)
    except Exception as exc:  # noqa: BLE001 - normalise SDK errors.
        message = f"Failed to generate AI summary: {exc}"
        logger.exception(message)
        raise LLMSummaryError(message) from exc

    if not summary or not summary.strip():
        message = "OpenAI returned an empty summary."
        logger.error(message)
        raise LLMSummaryError(message)

    if usage:
        logger.info(
            "AI summary generated successfully (%d chars, %d total tokens).",
            len(summary),
            usage.total_tokens,
        )
    else:
        logger.info("AI summary generated successfully (%d chars).", len(summary))
    return summary.strip(), usage


def _extract_usage(completion: Any) -> Optional[TokenUsage]:
    """Pull prompt / completion / total token counts from an API response."""
    usage = getattr(completion, "usage", None)
    if usage is None:
        return None
    try:
        prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total = int(getattr(usage, "total_tokens", 0) or (prompt + completion_tokens))
    except (TypeError, ValueError):
        return None
    return TokenUsage(
        prompt_tokens=prompt,
        completion_tokens=completion_tokens,
        total_tokens=total,
    )


def _call_openai(
    client: OpenAI,
    model: str,
    user_prompt: str,
    system_prompt: str = _SYSTEM_PROMPT,
    *,
    json_mode: bool = False,
) -> Tuple[str, Optional[TokenUsage]]:
    """Call OpenAI Chat Completions and return text + token usage.

    Args:
        client: The OpenAI client.
        model: The model name (e.g. ``gpt-5``).
        user_prompt: The user message containing the comparison JSON.
        system_prompt: System prompt to use (defaults to the holistic summary
            prompt; :func:`get_row_actions` passes the row-actions prompt).
        json_mode: When True, constrains the response to a valid JSON object
            (used by :func:`get_row_actions`; the narrative summary stays
            Markdown, so it never sets this).

    Returns:
        ``(response_text, token_usage)``.
    """
    kwargs: Dict[str, Any] = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    completion = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        **kwargs,
    )
    text = completion.choices[0].message.content or ""
    return text, _extract_usage(completion)


def get_row_actions(
    rows: list[Dict[str, Any]],
    config: OpenAIConfig,
    *,
    client: Optional[OpenAI] = None,
) -> Tuple[list[Dict[str, Any]], Optional[TokenUsage]]:
    """Generate one short, severity-tagged remediation action per row.

    Scoped to whatever rows the UI is currently showing (a layer's table, or
    one column's metrics in Layer 3) — small by construction (rows already
    visible on screen), so this never needs a cap the way a whole-report call
    would.

    Args:
        rows: Each row must have a unique ``"id"`` plus whatever fields
            describe the mismatch (metric/column/source/target/delta) — the
            exact shape is opaque to this function, it's just relayed to the
            model.
        config: OpenAI configuration.
        client: Optional pre-built client, primarily for testing / reuse.

    Returns:
        A ``(actions, token_usage)`` tuple. ``actions`` is a list of
        ``{"id", "severity", "action"}`` dicts, one per input row
        (best-effort — a malformed model response yields an empty list
        rather than raising, since a missing action column is a soft
        degradation, not a failed validation run). ``token_usage`` reflects
        the call regardless of whether parsing succeeded, so callers can
        still track spend on a malformed response.

    Raises:
        LLMSummaryError: If the OpenAI request itself fails.
    """
    if not rows:
        return [], None

    openai_client = client or _build_client(config)
    user_prompt = "Rows:\n" + json.dumps(rows, separators=(",", ":"), default=str)

    try:
        text, usage = _call_openai(
            openai_client,
            config.model,
            user_prompt,
            system_prompt=_ROW_ACTIONS_SYSTEM_PROMPT,
            json_mode=True,
        )
    except Exception as exc:  # noqa: BLE001 - normalise SDK errors.
        message = f"Failed to generate row actions: {exc}"
        logger.exception(message)
        raise LLMSummaryError(message) from exc

    try:
        parsed = json.loads(text)
        actions = parsed.get("actions", [])
        if not isinstance(actions, list):
            return [], usage
        return [a for a in actions if isinstance(a, dict) and "id" in a], usage
    except (json.JSONDecodeError, AttributeError):
        logger.warning("Row actions response was not valid JSON: %r", text[:200])
        return [], usage
