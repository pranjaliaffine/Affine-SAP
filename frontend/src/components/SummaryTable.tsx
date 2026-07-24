import type { ReactNode } from "react";
import type { MarkdownTable } from "../lib/aiSummaryParse";
import { StatusChip, parseStatus } from "./StatusChip";

interface SummaryTableProps {
  table: MarkdownTable;
  className?: string;
}

function cellContent(header: string, value: string): ReactNode {
  const isStatusCol = /status/i.test(header);
  if (isStatusCol) {
    const st = parseStatus(value);
    if (st) {
      // Always render canonical Pass / Warn / Fail (ignore AI "Passed"/"Failed").
      return <StatusChip status={st} />;
    }
  }
  // Keep backticks as inline code when present.
  if (value.includes("`")) {
    const parts = value.split(/(`[^`]+`)/g);
    return parts.map((part, i) => {
      if (part.startsWith("`") && part.endsWith("`")) {
        return <code key={i}>{part.slice(1, -1)}</code>;
      }
      return <span key={i}>{part}</span>;
    });
  }
  return value || "—";
}

/** Renders a parsed markdown pipe-table as a clean HTML table. */
export function SummaryTable({ table, className }: SummaryTableProps) {
  return (
    <div className={`table-scroll${className ? ` ${className}` : ""}`}>
      <table className="summary-table">
        <thead>
          <tr>
            {table.headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, ri) => (
            <tr key={ri}>
              {table.headers.map((h, ci) => (
                <td key={`${ri}-${h}`}>{cellContent(h, row[ci] ?? "")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
