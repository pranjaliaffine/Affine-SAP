import type { DiffEntry, SchemaComparison } from "../types";
import type { MarkdownTable } from "../lib/aiSummaryParse";
import { useLayerActions } from "../lib/useLayerActions";
import { SummaryTable } from "./SummaryTable";
import { StatusChip } from "./StatusChip";

interface SchemaLayerProps {
  data: SchemaComparison;
  aiEnabled: boolean;
  openaiModel: string;
}

interface CategoryRow {
  category: string;
  source: string;
  target: string;
  status: string;
  impact: string;
  hasIssue: boolean;
  fallbackAction: string;
}

function formatCols(items: string[], limit = 6): string {
  if (!items.length) return "None";
  const shown = items.slice(0, limit).map((c) => `\`${c}\``).join(", ");
  const more = items.length > limit ? ` (+${items.length - limit} more)` : "";
  return `${items.length}: ${shown}${more}`;
}

function formatDiff(rows: DiffEntry[], label: string): { source: string; target: string } {
  if (!rows.length) return { source: "None", target: "None" };
  const sample = rows
    .slice(0, 4)
    .map((r) => `\`${r.column}\``)
    .join(", ");
  const more = rows.length > 4 ? ` (+${rows.length - 4})` : "";
  return {
    source: `${rows.length} ${label}${more}: ${sample}`,
    target: `${rows.length} differ`,
  };
}

/** Compact category overview built from the structured comparison JSON. */
function buildCategories(data: SchemaComparison): CategoryRow[] {
  const categories: CategoryRow[] = [];

  const push = (
    category: string,
    hasIssue: boolean,
    source: string,
    target: string,
    impact: string,
    fallbackAction: string,
    warn = false,
  ) => {
    categories.push({
      category,
      source,
      target,
      status: hasIssue ? (warn ? "Warn" : "Fail") : "Pass",
      impact: hasIssue ? impact : "No differences detected",
      hasIssue,
      fallbackAction: hasIssue ? fallbackAction : "None",
    });
  };

  push(
    "Missing Columns",
    data.missing_columns.length > 0,
    formatCols(data.missing_columns),
    data.missing_columns.length ? `${data.missing_columns.length} missing in target` : "None",
    "Target may omit required fields",
    data.missing_columns.length
      ? `Add ${data.missing_columns.slice(0, 6).map((c) => `\`${c}\``).join(", ")}`
      : "None",
  );

  push(
    "Extra Columns",
    data.extra_columns.length > 0,
    "None",
    formatCols(data.extra_columns),
    "Target has columns absent from source",
    data.extra_columns.length
      ? `Review ${data.extra_columns.slice(0, 6).map((c) => `\`${c}\``).join(", ")}`
      : "None",
  );

  const dt = formatDiff(data.datatype_difference, "datatype");
  push(
    "Data Type Differences",
    data.datatype_difference.length > 0,
    dt.source,
    dt.target,
    "Casting / precision risk",
    "Align datatypes",
    true,
  );

  const len = formatDiff(data.length_difference, "length");
  push(
    "Length Difference",
    data.length_difference.length > 0,
    len.source,
    len.target,
    "Truncation risk",
    "Align lengths",
  );

  const prec = formatDiff(data.precision_difference, "precision");
  push(
    "Precision Difference",
    data.precision_difference.length > 0,
    prec.source,
    prec.target,
    "Numeric precision drift",
    "Align precision",
  );

  const scale = formatDiff(data.scale_difference, "scale");
  push(
    "Scale Differences",
    data.scale_difference.length > 0,
    scale.source,
    scale.target,
    "Scale / rounding drift",
    "Align scale",
    true,
  );

  const nullable = formatDiff(data.nullable_difference, "nullable");
  push(
    "Nullable Differences",
    data.nullable_difference.length > 0,
    nullable.source,
    nullable.target,
    "Null-constraint mismatch",
    "Align nullability",
  );

  const defaults = formatDiff(data.default_difference, "default");
  push(
    "Default Differences",
    data.default_difference.length > 0,
    defaults.source,
    defaults.target,
    "Default-value mismatch",
    "Align defaults",
  );

  push(
    "Column Order",
    data.column_order_difference.length > 0,
    `${data.column_order_difference.length} columns reordered`,
    `${data.column_order_difference.length} columns reordered`,
    "Positional mapping risk",
    "Confirm name-based mapping",
    true,
  );

  push(
    "Primary Key Difference",
    data.primary_key_difference,
    data.primary_key_difference ? "Differs" : "Match",
    data.primary_key_difference ? "Differs" : "Match",
    "Key integrity risk",
    "Align primary keys",
  );

  return categories;
}

export function SchemaLayer({ data, aiEnabled, openaiModel }: SchemaLayerProps) {
  const categories = buildCategories(data);
  const hasIssues = categories.some((c) => c.hasIssue);

  const mismatchRows = categories
    .filter((c) => c.hasIssue)
    .map((c) => ({
      id: c.category,
      category: c.category,
      source: c.source,
      target: c.target,
      businessImpact: c.impact,
    }));
  const actionsState = useLayerActions("schema", mismatchRows, aiEnabled, openaiModel);

  const headers = ["Category", "Source", "Target", "Status", "Business Impact", "Next Action"];
  const rows = categories.map((c) => {
    let action = c.fallbackAction;
    if (c.hasIssue && aiEnabled) {
      if (actionsState.status === "loading") {
        action = "Generating…";
      } else {
        const ai = actionsState.actions[c.category];
        action = ai ? `[${ai.severity}] ${ai.action}` : c.fallbackAction;
      }
    }
    return [c.category, c.source, c.target, c.status, c.impact, action];
  });

  const table: MarkdownTable = { headers, rows, markdown: "" };

  return (
    <div className="layer">
      <div className="layer-toolbar">
        <p className="layer-status">
          Schema status:{" "}
          <StatusChip
            status={hasIssues ? "fail" : "pass"}
            label={hasIssues ? "Differences found" : "Aligned"}
          />
        </p>
        <p className="hint">
          Compact schema overview from comparison result.
          {actionsState.status === "error" ? ` Actions: ${actionsState.error}` : ""}
        </p>
      </div>
      <SummaryTable table={table} />
    </div>
  );
}
