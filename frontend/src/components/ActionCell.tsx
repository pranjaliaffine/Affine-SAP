import type { LayerAction } from "../types";

interface ActionCellProps {
  action: LayerAction | undefined;
  loading: boolean;
  applicable: boolean;
}

const SEVERITY_CLASS: Record<string, string> = {
  Critical: "chip-fail",
  High: "chip-fail",
  Medium: "chip-warn",
  Low: "chip-unknown",
};

/** Renders one AI-generated action + severity badge, or a neutral placeholder. */
export function ActionCell({ action, loading, applicable }: ActionCellProps) {
  if (!applicable) return <span className="muted">—</span>;
  if (loading) return <span className="hint">Generating…</span>;
  if (!action) return <span className="muted">—</span>;
  return (
    <div className="action-cell">
      <span className={`chip ${SEVERITY_CLASS[action.severity] ?? "chip-unknown"}`}>
        {action.severity}
      </span>
      <span className="action-text">{action.action}</span>
    </div>
  );
}
