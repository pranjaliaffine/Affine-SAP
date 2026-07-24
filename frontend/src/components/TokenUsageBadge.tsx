import type { AiState } from "../lib/aiState";

interface TokenUsageBadgeProps {
  state: AiState;
}

function formatCount(n: number): string {
  return n.toLocaleString();
}

function formatCost(usd: number): string {
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`;
}

/** Compact per-run OpenAI token usage for the AI Summary accordion badge. */
export function TokenUsageBadge({ state }: TokenUsageBadgeProps) {
  if (state.status === "idle") {
    return (
      <div className="token-usage token-usage-muted" title="Expand to generate the AI summary">
        Tokens: n/a
      </div>
    );
  }
  if (state.status === "loading") {
    return (
      <div className="token-usage token-usage-muted" title="Generating…">
        Tokens: …
      </div>
    );
  }
  if (state.status === "error") {
    return (
      <div className="token-usage token-usage-muted" title={state.message}>
        Tokens: error
      </div>
    );
  }
  if (!state.usage) {
    return (
      <div className="token-usage token-usage-muted" title="No usage returned for this run">
        Tokens: —
      </div>
    );
  }

  const usage = state.usage;
  const cost = state.cost;
  return (
    <div
      className="token-usage"
      title={`Prompt ${usage.prompt_tokens} · Completion ${usage.completion_tokens} · Total ${usage.total_tokens}${
        cost != null ? ` · Est. cost ${formatCost(cost)}` : ""
      }`}
    >
      <span className="token-usage-label">Tokens this run</span>
      <span className="token-usage-total">{formatCount(usage.total_tokens)}</span>
      <span className="token-usage-detail">
        {formatCount(usage.prompt_tokens)} in · {formatCount(usage.completion_tokens)} out
        {cost != null ? ` · ${formatCost(cost)}` : ""}
      </span>
    </div>
  );
}
