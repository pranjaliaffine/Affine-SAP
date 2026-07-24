import { useSyncExternalStore } from "react";
import type { TokenUsage } from "../types";

/**
 * LLM usage for the current validation run (selected source/target tables).
 * Resets when a new run starts or the page is refreshed — not cumulative
 * across multiple runs in the same browser tab.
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

function emptyUsage(): SessionUsage {
  return {
    schema: emptyCategory(),
    table: emptyCategory(),
    column: emptyCategory(),
    ai_summary: emptyCategory(),
  };
}

let usage: SessionUsage = emptyUsage();
/** Identity of the run currently being tallied — tables + run timestamp. */
let activeRunKey: string | null = null;

const listeners = new Set<() => void>();

function notify(): void {
  listeners.forEach((l) => l());
}

/** Build a stable key for the selected tables + validation run. */
export function buildRunUsageKey(
  sourceSchema: string,
  sourceTable: string,
  targetSchema: string,
  targetTable: string,
  runTimestamp?: string | null,
): string {
  return [
    sourceSchema.trim(),
    sourceTable.trim(),
    targetSchema.trim(),
    targetTable.trim(),
    runTimestamp ?? "",
  ].join("|");
}

/**
 * Start (or re-start) the usage tally for a validation run. Clears prior
 * totals whenever the selected tables or run identity change.
 */
export function beginRunUsage(runKey: string): void {
  if (activeRunKey === runKey) return;
  activeRunKey = runKey;
  usage = emptyUsage();
  notify();
}

/** Clear usage (e.g. form tables changed before the next run completes). */
export function resetRunUsage(): void {
  activeRunKey = null;
  usage = emptyUsage();
  notify();
}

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
  notify();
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
