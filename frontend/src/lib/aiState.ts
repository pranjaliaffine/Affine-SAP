import type { TokenUsage } from "../types";

/**
 * On-demand AI summary fetch state, owned by ReportView. Generation starts
 * only when the AI Summary accordion is opened (not on every validation run).
 */
export type AiState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "ready"; text: string; usage: TokenUsage | null; cost: number | null }
  | { status: "error"; message: string };
