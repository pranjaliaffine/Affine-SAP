import type { OverallStatus } from "../types";

export type ChipStatus = OverallStatus | "pass" | "warn" | "fail" | "unknown";

interface StatusChipProps {
  status: ChipStatus;
  /** Optional non-status caption (e.g. "3 mismatches"). Status words are normalized. */
  label?: string;
}

/** Canonical status labels used everywhere in the UI. */
export const STATUS_LABELS: Record<ChipStatus, string> = {
  pass: "Pass",
  warn: "Warn",
  fail: "Fail",
  unknown: "—",
};

/** Map free-text / AI status words onto a chip status. */
export function parseStatus(text: string | null | undefined): ChipStatus | null {
  if (!text) return null;
  const t = text.trim().toLowerCase();
  if (!t) return null;
  if (/\b(fail|failed|failure|error|critical)\b/.test(t)) return "fail";
  if (/\b(warn|warning|moderate)\b/.test(t)) return "warn";
  if (/\b(pass|passed|ok|aligned|match|success|none|no difference)\b/.test(t)) {
    return "pass";
  }
  return null;
}

function isStatusWord(text: string): boolean {
  return parseStatus(text) !== null && /^[\w\s/-]+$/i.test(text.trim()) && text.trim().split(/\s+/).length <= 2;
}

export function StatusChip({ status, label }: StatusChipProps) {
  // Prefer canonical Pass / Warn / Fail — never show "Failed" vs "Fail" side by side.
  const text =
    label && !isStatusWord(label) ? label : STATUS_LABELS[status] ?? String(status);
  return <span className={`chip chip-${status}`}>{text}</span>;
}

export function matchToStatus(match: boolean | null | undefined): "pass" | "fail" | "unknown" {
  if (match === true) return "pass";
  if (match === false) return "fail";
  return "unknown";
}
