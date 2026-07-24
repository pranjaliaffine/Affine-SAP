import { useEffect, useState } from "react";
import { ApiError, fetchLayerActions } from "../api";
import type { LayerAction, LayerActionsResponse } from "../types";
import { buildLlmCacheKey, getCachedLlmResponse, setCachedLlmResponse } from "./llmResponseCache";
import { recordLlmUsage, type UsageCategory } from "./sessionUsage";

function categoryForLayer(layer: string): UsageCategory {
  if (layer.startsWith("column")) return "column";
  if (layer === "table") return "table";
  return "schema";
}

export interface ActionRow {
  id: string;
  [key: string]: unknown;
}

export interface LayerActionsState {
  status: "idle" | "loading" | "ready" | "error";
  actions: Record<string, LayerAction>;
  error?: string;
}

/**
 * Fetches one short, severity-tagged action per row from /api/layer-actions,
 * scoped to whatever rows a layer is currently showing (always small — a
 * full layer table or one selected column's metrics). Disabled entirely
 * when AI isn't configured, or when there are no mismatched rows to explain.
 */
export function useLayerActions(
  layer: string,
  rows: ActionRow[],
  enabled: boolean,
  openaiModel: string,
): LayerActionsState {
  const [state, setState] = useState<LayerActionsState>({ status: "idle", actions: {} });
  // Full row content (not just ids) — two runs can share row ids (e.g. the
  // same metric_key) but have different source/target/delta values, so the
  // cache must key on the actual request content to never serve a stale
  // action for genuinely different data.
  const rowKey = JSON.stringify(rows);

  useEffect(() => {
    if (!enabled || rows.length === 0) {
      setState({ status: "idle", actions: {} });
      return;
    }

    const cacheKey = buildLlmCacheKey("layer-actions", layer, openaiModel, rowKey);
    const cached = getCachedLlmResponse<LayerActionsResponse>(cacheKey);
    if (cached) {
      const map: Record<string, LayerAction> = {};
      for (const a of cached.actions) map[a.id] = a;
      setState({ status: "ready", actions: map });
      return;
    }

    let cancelled = false;
    const startedAt = performance.now();
    setState({ status: "loading", actions: {} });
    fetchLayerActions(layer, rows, openaiModel)
      .then((res) => {
        setCachedLlmResponse(cacheKey, res);
        recordLlmUsage(
          categoryForLayer(layer),
          res.token_usage,
          res.estimated_cost_usd,
          (performance.now() - startedAt) / 1000,
        );
        if (cancelled) return;
        const map: Record<string, LayerAction> = {};
        for (const a of res.actions) map[a.id] = a;
        setState({ status: "ready", actions: map });
      })
      .catch((err) => {
        if (cancelled) return;
        setState({
          status: "error",
          actions: {},
          error: err instanceof ApiError ? err.message : "Could not generate actions",
        });
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layer, rowKey, enabled, openaiModel]);

  return state;
}
