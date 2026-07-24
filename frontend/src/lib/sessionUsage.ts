import { useSyncExternalStore } from "react";
import type { TokenUsage } from "../types";

/**
 * Cumulative LLM usage for the current browser session (page load to page
 * close) — every AI Summary generation and every per-row layer-actions call
 * feeds into this, not just the most recent one. Module-level so any
 * component can record/read it without threading props through the tree.
 */
export type UsageCategory = "schema" | "table" | "column" | "ai_summary";

export interface CategoryUsage {
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  cost_known: boolean;
  elapsed_seconds: number;
}

export type SessionUsage = Record<UsageCategory, CategoryUsage>;

function emptyCategory(): CategoryUsage {
  return {
    calls: 0,
    prompt_tokens: 0,
    completion_tokens: 0,
    total_tokens: 0,
    cost_usd: 0,
    cost_known: true,
    elapsed_seconds: 0,
  };
}

let usage: SessionUsage = {
  schema: emptyCategory(),
  table: emptyCategory(),
  column: emptyCategory(),
  ai_summary: emptyCategory(),
};

const listeners = new Set<() => void>();

export function recordLlmUsage(
  category: UsageCategory,
  tokenUsage: TokenUsage | null,
  costUsd: number | null,
  elapsedSeconds: number,
): void {
  const prev = usage[category];
  usage = {
    ...usage,
    [category]: {
      calls: prev.calls + 1,
      prompt_tokens: prev.prompt_tokens + (tokenUsage?.prompt_tokens ?? 0),
      completion_tokens: prev.completion_tokens + (tokenUsage?.completion_tokens ?? 0),
      total_tokens: prev.total_tokens + (tokenUsage?.total_tokens ?? 0),
      cost_usd: prev.cost_usd + (costUsd ?? 0),
      cost_known: prev.cost_known && (tokenUsage == null || costUsd != null),
      elapsed_seconds: prev.elapsed_seconds + elapsedSeconds,
    },
  };
  listeners.forEach((l) => l());
}

function getSnapshot(): SessionUsage {
  return usage;
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

export function useSessionUsage(): SessionUsage {
  return useSyncExternalStore(subscribe, getSnapshot);
}
