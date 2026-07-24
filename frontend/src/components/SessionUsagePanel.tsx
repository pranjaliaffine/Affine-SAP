import type { Timings } from "../types";
import { useSessionUsage, type UsageCategory } from "../lib/sessionUsage";

interface SessionUsagePanelProps {
  schemaTimings?: Timings;
  tableTimings?: Timings;
  columnTimings?: Timings;
}

const ROWS: { category: UsageCategory; label: string }[] = [
  { category: "schema", label: "Layer 1 – Schema" },
  { category: "table", label: "Layer 2 – Table-Level" },
  { category: "column", label: "Layer 3 – Column-Level" },
  { category: "ai_summary", label: "AI Summary" },
];

function fetchTime(timings?: Timings): number | null {
  if (!timings) return null;
  return timings.total ?? Object.values(timings).reduce((a, b) => a + b, 0);
}

function formatSeconds(v: number): string {
  return `${v.toFixed(2)}s`;
}

function formatCost(usd: number): string {
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`;
}

/** Session-wide (this page load, not just the latest run) breakdown of data-
 * fetch time per layer plus every LLM call made so far — AI Summary
 * generations and per-row layer-actions calls alike, which otherwise never
 * surface a combined token/cost total anywhere in the UI. */
export function SessionUsagePanel({
  schemaTimings,
  tableTimings,
  columnTimings,
}: SessionUsagePanelProps) {
  const usage = useSessionUsage();
  const fetchTimes: Record<UsageCategory, number | null> = {
    schema: fetchTime(schemaTimings),
    table: fetchTime(tableTimings),
    column: fetchTime(columnTimings),
    ai_summary: null,
  };

  const totalTokens = ROWS.reduce((sum, r) => sum + usage[r.category].total_tokens, 0);
  const totalCost = ROWS.reduce((sum, r) => sum + usage[r.category].cost_usd, 0);
  const totalCostKnown = ROWS.every((r) => usage[r.category].cost_known);
  const totalCalls = ROWS.reduce((sum, r) => sum + usage[r.category].calls, 0);
  const totalFetchTime = ROWS.reduce((sum, r) => sum + (fetchTimes[r.category] ?? 0), 0);
  const totalAiTime = ROWS.reduce((sum, r) => sum + usage[r.category].elapsed_seconds, 0);

  return (
    <div className="table-scroll">
      <table className="timing-table">
        <thead>
          <tr>
            <th>Layer</th>
            <th>Data fetch time</th>
            <th>AI calls</th>
            <th>AI time</th>
            <th>Tokens (in/out)</th>
            <th>Est. cost</th>
          </tr>
        </thead>
        <tbody>
          {ROWS.map(({ category, label }) => {
            const u = usage[category];
            const ft = fetchTimes[category];
            return (
              <tr key={category}>
                <td>{label}</td>
                <td>{ft != null ? <code>{formatSeconds(ft)}</code> : <span className="muted">—</span>}</td>
                <td>{u.calls}</td>
                <td>
                  {u.calls > 0 ? <code>{formatSeconds(u.elapsed_seconds)}</code> : <span className="muted">—</span>}
                </td>
                <td>
                  {u.calls > 0 ? (
                    <code>
                      {u.total_tokens.toLocaleString()} ({u.prompt_tokens.toLocaleString()}/
                      {u.completion_tokens.toLocaleString()})
                    </code>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td>
                  {u.calls > 0 && u.cost_known ? (
                    <code>{formatCost(u.cost_usd)}</code>
                  ) : u.calls > 0 ? (
                    <span className="muted">unknown model pricing</span>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
              </tr>
            );
          })}
          <tr className="timing-total-row">
            <td>
              <strong>Session total</strong>
            </td>
            <td>
              <code>{formatSeconds(totalFetchTime)}</code>
            </td>
            <td>{totalCalls}</td>
            <td>
              <code>{formatSeconds(totalAiTime)}</code>
            </td>
            <td>
              <code>{totalTokens.toLocaleString()}</code>
            </td>
            <td>
              {totalCalls > 0 && totalCostKnown ? (
                <code>{formatCost(totalCost)}</code>
              ) : (
                <span className="muted">—</span>
              )}
            </td>
          </tr>
        </tbody>
      </table>
      <p className="hint">
        Cumulative for this browser session — includes every AI Summary generation and per-row
        action call so far, not just the most recent one.
      </p>
    </div>
  );
}
