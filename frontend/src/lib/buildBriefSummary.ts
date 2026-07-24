import type { TableLevelValidation, ValidationResult } from "../types";
import type { ChipStatus } from "../components/StatusChip";

export interface BriefSummary {
  headline: string;
  bullets: string[];
  status: ChipStatus;
}

const HARD_FAIL_KEYS = new Set([
  "row_count",
  "duplicate_count",
  "deleted_rows",
  "inserted_rows",
  "checksum_sha256",
]);

function statusWord(status: ChipStatus): string {
  if (status === "pass") return "passed";
  if (status === "warn") return "passed with warnings";
  if (status === "fail") return "failed";
  return "is in progress";
}

/**
 * Build a short, human-readable summary of the run so far. Layer 2 is
 * optional — it's only fetched once the user selects it in the layer
 * picker, so the brief (and overall status) degrade to "not yet checked"
 * until then rather than waiting on it.
 */
export function buildBriefSummary(
  result: ValidationResult,
  tableLevelValidation: TableLevelValidation | null,
): BriefSummary {
  const schema = result.schema_comparison;

  const missing = schema.missing_columns.length;
  const extra = schema.extra_columns.length;
  const attrDiffs =
    schema.datatype_difference.length +
    schema.length_difference.length +
    schema.precision_difference.length +
    schema.scale_difference.length +
    schema.nullable_difference.length +
    schema.default_difference.length +
    schema.column_order_difference.length;
  const pkDiff = schema.primary_key_difference;
  const schemaHasIssues = missing > 0 || extra > 0 || attrDiffs > 0 || pkDiff;

  const metrics = tableLevelValidation?.metrics_report_table ?? null;
  const mismatches = metrics?.filter((m) => m.match === false) ?? [];
  const hardFails = mismatches.filter((m) => HARD_FAIL_KEYS.has(m.metric_key));

  const sourceLabel = `${result.source.schema}.${result.source.table}`;
  const targetLabel = `${result.target.schema}.${result.target.table}`;

  let status: ChipStatus;
  if (schemaHasIssues || hardFails.length > 0) {
    status = "fail";
  } else if (metrics === null) {
    status = "unknown";
  } else if (mismatches.length > 0) {
    status = "warn";
  } else {
    status = "pass";
  }

  const headline = `${sourceLabel} vs ${targetLabel} — validation ${statusWord(status)}.`;

  const bullets: string[] = [];

  if (!schemaHasIssues) {
    bullets.push("Layer 1 (schema): structures align — no column or primary-key drift.");
  } else {
    const parts: string[] = [];
    if (missing) parts.push(`${missing} missing column${missing === 1 ? "" : "s"}`);
    if (extra) parts.push(`${extra} extra column${extra === 1 ? "" : "s"}`);
    if (attrDiffs) parts.push(`${attrDiffs} attribute difference${attrDiffs === 1 ? "" : "s"}`);
    if (pkDiff) parts.push("primary-key mismatch");
    bullets.push(`Layer 1 (schema): ${parts.join("; ")}.`);
  }

  if (metrics === null) {
    bullets.push("Layer 2 (table-level): not yet checked — select this layer to run it.");
  } else if (mismatches.length === 0) {
    bullets.push("Layer 2 (table-level): all metrics match between source and target.");
  } else {
    const names = mismatches.slice(0, 4).map((m) => m.metric);
    const more = mismatches.length > 4 ? ` (+${mismatches.length - 4} more)` : "";
    const severity =
      hardFails.length > 0
        ? `${hardFails.length} critical metric mismatch${hardFails.length === 1 ? "" : "es"}`
        : `${mismatches.length} metric mismatch${mismatches.length === 1 ? "" : "es"}`;
    bullets.push(`Layer 2 (table-level): ${severity} — ${names.join(", ")}${more}.`);
  }

  if (status === "unknown") {
    bullets.push("Overall: pending — table-level checks haven't run yet.");
  } else if (status === "pass") {
    bullets.push("Overall: safe to treat as aligned for this comparison run.");
  } else if (status === "warn") {
    bullets.push("Overall: review warnings before promoting; no hard row-count / key failures detected.");
  } else {
    bullets.push("Overall: resolve failed schema or table-level checks before promotion.");
  }

  return { headline, bullets, status };
}
