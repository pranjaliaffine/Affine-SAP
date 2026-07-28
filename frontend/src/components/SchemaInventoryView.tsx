import { StatusChip } from "./StatusChip";
import type { MatchedTableRow, SchemaInventoryResult, SchemaPresenceRow } from "../types";

interface SchemaInventoryViewProps {
  result: SchemaInventoryResult;
  onOpenTable: (tableName: string) => void;
}

function formatCount(value: number | null | undefined): string {
  if (value == null) return "—";
  return value.toLocaleString();
}

function formatDiffCategories(row: MatchedTableRow): string {
  const s = row.difference_summary;
  const parts: string[] = [];
  if (s.missing_columns) parts.push(`${s.missing_columns} missing col`);
  if (s.extra_columns) parts.push(`${s.extra_columns} extra col`);
  if (s.datatype_difference) parts.push(`${s.datatype_difference} type`);
  if (s.length_difference) parts.push(`${s.length_difference} length`);
  if (s.precision_difference) parts.push(`${s.precision_difference} precision`);
  if (s.scale_difference) parts.push(`${s.scale_difference} scale`);
  if (s.nullable_difference) parts.push(`${s.nullable_difference} nullability`);
  if (s.default_difference) parts.push(`${s.default_difference} default`);
  if (s.column_order_difference) parts.push(`${s.column_order_difference} order`);
  if (s.primary_key_difference) parts.push("PK");
  return parts.length ? parts.join(", ") : "—";
}

function PresenceTable({
  title,
  tables,
  emptyLabel,
}: {
  title: string;
  tables: SchemaPresenceRow[];
  emptyLabel: string;
}) {
  return (
    <section className="schema-inv-section">
      <h3>
        {title} <span className="schema-inv-count">({tables.length})</span>
      </h3>
      {tables.length === 0 ? (
        <p className="hint">{emptyLabel}</p>
      ) : (
        <div className="table-scroll">
          <table className="summary-table">
            <thead>
              <tr>
                <th>Table</th>
                <th>Rows</th>
                <th>Columns</th>
              </tr>
            </thead>
            <tbody>
              {tables.map((row) => (
                <tr key={row.table}>
                  <td>
                    <code>{row.table}</code>
                  </td>
                  <td>{formatCount(row.row_count)}</td>
                  <td>{formatCount(row.column_count)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function SchemaInventoryView({ result, onOpenTable }: SchemaInventoryViewProps) {
  const { summary } = result;
  const failed = result.matched_tables.filter((r) => r.status === "fail");
  const passed = result.matched_tables.filter((r) => r.status === "pass");

  return (
    <div className="report schema-inventory">
      <header className="report-header">
        <div>
          <h2>Schema comparison</h2>
          <p className="report-meta">
            <code>{result.source_schema}</code>
            {" ↔ "}
            <code>{result.target_schema}</code>
            {" · "}
            {new Date(result.run_timestamp).toLocaleString()}
          </p>
        </div>
        <StatusChip status={summary.overall_status} />
      </header>

      <div className="schema-inv-stats">
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.source_table_count}</span>
          <span className="schema-inv-stat-label">Source tables</span>
        </div>
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.target_table_count}</span>
          <span className="schema-inv-stat-label">Target tables</span>
        </div>
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.matched_count}</span>
          <span className="schema-inv-stat-label">Matched</span>
        </div>
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.matched_pass_count}</span>
          <span className="schema-inv-stat-label">Schema pass</span>
        </div>
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.matched_fail_count}</span>
          <span className="schema-inv-stat-label">Schema fail</span>
        </div>
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.only_in_source_count}</span>
          <span className="schema-inv-stat-label">Only in source</span>
        </div>
        <div className="schema-inv-stat">
          <span className="schema-inv-stat-value">{summary.only_in_target_count}</span>
          <span className="schema-inv-stat-label">Only in target</span>
        </div>
      </div>

      <div className="schema-inv-grid">
        <PresenceTable
          title="Only in source"
          tables={result.only_in_source}
          emptyLabel="No tables unique to source."
        />
        <PresenceTable
          title="Only in target"
          tables={result.only_in_target}
          emptyLabel="No tables unique to target."
        />
      </div>

      <section className="schema-inv-section">
        <h3>
          Matched tables with schema differences{" "}
          <span className="schema-inv-count">({failed.length})</span>
        </h3>
        {failed.length === 0 ? (
          <p className="hint">All matched tables have identical column schemas and primary keys.</p>
        ) : (
          <div className="table-scroll">
            <table className="summary-table">
              <thead>
                <tr>
                  <th>Table</th>
                  <th>Status</th>
                  <th>Rows (src / tgt)</th>
                  <th>Columns (src / tgt)</th>
                  <th>Diffs</th>
                  <th>Categories</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {failed.map((row) => (
                  <tr key={row.table}>
                    <td>
                      <code>{row.table}</code>
                    </td>
                    <td>
                      <StatusChip status={row.status} />
                    </td>
                    <td>
                      {formatCount(row.source_row_count)} / {formatCount(row.target_row_count)}
                    </td>
                    <td>
                      {row.source_column_count} / {row.target_column_count}
                    </td>
                    <td>{row.difference_count}</td>
                    <td className="schema-inv-cats">{formatDiffCategories(row)}</td>
                    <td>
                      <button
                        type="button"
                        className="btn-link"
                        onClick={() => onOpenTable(row.table)}
                      >
                        Open table validation
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {passed.length > 0 ? (
        <details className="schema-inv-section">
          <summary>Matched tables — schema pass ({passed.length})</summary>
          <div className="table-scroll" style={{ marginTop: 12 }}>
            <table className="summary-table">
              <thead>
                <tr>
                  <th>Table</th>
                  <th>Status</th>
                  <th>Rows (src / tgt)</th>
                  <th>Columns (src / tgt)</th>
                  <th>Primary key</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {passed.map((row) => (
                  <tr key={row.table}>
                    <td>
                      <code>{row.table}</code>
                    </td>
                    <td>
                      <StatusChip status={row.status} />
                    </td>
                    <td>
                      {formatCount(row.source_row_count)} / {formatCount(row.target_row_count)}
                    </td>
                    <td>
                      {row.source_column_count} / {row.target_column_count}
                    </td>
                    <td>
                      <code>
                        {row.source_primary_keys.length
                          ? row.source_primary_keys.join(", ")
                          : "—"}
                      </code>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn-link"
                        onClick={() => onOpenTable(row.table)}
                      >
                        Open table validation
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}

      {result.timings?.total != null ? (
        <p className="hint" style={{ marginTop: 12 }}>
          Completed in {result.timings.total}s
        </p>
      ) : null}
    </div>
  );
}
