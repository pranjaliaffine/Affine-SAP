import type { LayerAction } from "../types";

interface ActionCellProps {
  action: LayerAction | undefined;
  loading: boolean;
  applicable: boolean;
}

/** Renders one AI-generated action, or a neutral placeholder. */
export function ActionCell({ action, loading, applicable }: ActionCellProps) {
  if (!applicable) return <span className="muted">—</span>;
  if (loading) return <span className="hint">Generating…</span>;
  if (!action) return <span className="muted">—</span>;
  return <span className="action-text">{action.action}</span>;
}
