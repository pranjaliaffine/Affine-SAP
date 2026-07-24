/**
 * Session-scoped cache for LLM responses (AI Summary + per-row layer
 * actions), keyed by the exact request content — not just a layer name or
 * row count. Module-level (survives component unmount/remount, cleared only
 * on a full page reload), so revisiting the same column in Layer 3, or
 * reopening the AI Summary accordion for data already summarized, serves
 * the cached response instead of calling OpenAI again. A cache hit records
 * no new token usage, since nothing was actually (re-)generated.
 */
const cache = new Map<string, unknown>();

export function getCachedLlmResponse<T>(key: string): T | undefined {
  return cache.get(key) as T | undefined;
}

export function setCachedLlmResponse<T>(key: string, value: T): void {
  cache.set(key, value);
}

/** Stable-ish key from request content — small payloads only (rows already
 * curated by the UI to what's visible, or the compact comparison report). */
export function buildLlmCacheKey(...parts: unknown[]): string {
  return parts.map((p) => (typeof p === "string" ? p : JSON.stringify(p))).join("::");
}
