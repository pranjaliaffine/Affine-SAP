import type { Timings } from "../types";

interface TimingBreakdownProps {
  timings?: Timings;
}

const STEP_LABELS: Record<string, string> = {
  hana_connect: "Connect to HANA",
  source_metadata: "Source: column metadata",
  source_primary_keys: "Source: primary keys",
  target_metadata: "Target: column metadata",
  target_primary_keys: "Target: primary keys",
  schema_comparison: "Schema comparison (Layer 1)",
  table_metrics_source: "Source: table-level metrics",
  table_metrics_target: "Target: table-level metrics",
  table_level_comparison: "Table-level comparison (Layer 2)",
  column_aggregates_source: "Source: column-level aggregates",
  column_aggregates_target: "Target: column-level aggregates",
  column_level_comparison: "Column-level comparison (Layer 3)",
  ai_summary: "AI summary (OpenAI)",
  total: "Total",
};

function formatSeconds(v: number): string {
  return `${v.toFixed(2)}s`;
}

export function TimingBreakdown({ timings }: TimingBreakdownProps) {
  if (!timings || Object.keys(timings).length === 0) return null;

  const total = timings.total ?? Object.values(timings).reduce((a, b) => a + b, 0);
  const steps = Object.entries(timings).filter(([key]) => key !== "total");

  return (
    <div className="table-scroll">
      <table className="timing-table">
        <thead>
          <tr>
            <th>Step</th>
            <th>Time</th>
            <th>Share</th>
          </tr>
        </thead>
        <tbody>
          {steps.map(([key, value]) => {
            const pct = total > 0 ? Math.round((value / total) * 100) : 0;
            return (
              <tr key={key}>
                <td>{STEP_LABELS[key] ?? key}</td>
                <td>
                  <code>{formatSeconds(value)}</code>
                </td>
                <td>
                  <div className="timing-bar-track">
                    <div className="timing-bar-fill" style={{ width: `${pct}%` }} />
                    <span className="timing-bar-label">{pct}%</span>
                  </div>
                </td>
              </tr>
            );
          })}
          <tr className="timing-total-row">
            <td>
              <strong>{STEP_LABELS.total}</strong>
            </td>
            <td>
              <code>{formatSeconds(total)}</code>
            </td>
            <td />
          </tr>
        </tbody>
      </table>
    </div>
  );
}
