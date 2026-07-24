import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ReactNode } from "react";
import type { AiState } from "../lib/aiState";
import { StatusChip, parseStatus } from "./StatusChip";

interface AiSummaryProps {
  state: AiState;
  onRetry: () => void;
}

function textOf(node: ReactNode): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (typeof node === "object" && "props" in node) {
    const props = (node as { props?: { children?: ReactNode } }).props;
    return textOf(props?.children);
  }
  return "";
}

const STATUS_ONLY = /^(pass(ed)?|fail(ed)?|warn(ing)?|ok)$/i;

const markdownComponents: Components = {
  td({ children, ...props }) {
    const raw = textOf(children).trim();
    const st = parseStatus(raw);
    if (st && STATUS_ONLY.test(raw)) {
      return (
        <td {...props}>
          <StatusChip status={st} />
        </td>
      );
    }
    return <td {...props}>{children}</td>;
  },
};

export function AiSummary({ state, onRetry }: AiSummaryProps) {
  if (state.status === "idle" || state.status === "loading") {
    return <p className="hint">Generating AI summary…</p>;
  }
  if (state.status === "error") {
    return (
      <p className="hint catalog-error">
        {state.message}{" "}
        <button type="button" className="link-btn" onClick={onRetry}>
          Retry
        </button>
      </p>
    );
  }
  if (!state.text) {
    return <p className="hint">No AI summary returned.</p>;
  }
  return (
    <div className="markdown-body">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
        {state.text}
      </ReactMarkdown>
    </div>
  );
}
