import { useMemo, useState } from "react";
import type { ColumnLevelValidation, ColumnMetricRow } from "../types";
import { formatCell } from "../lib/format";
import { useLayerActions } from "../lib/useLayerActions";
import { ActionCell } from "./ActionCell";
import { SearchableSelectField } from "./SearchableSelectField";
import { StatusChip, matchToStatus } from "./StatusChip";

interface ColumnLayerProps {
  data?: ColumnLevelValidation;
  aiEnabled: boolean;
  openaiModel: string;
}

interface ColumnGroup {
  column: string;
  columnType?: string;
  rows: ColumnMetricRow[];
  totalMetrics: number;
  passedMetrics: number;
  failCount: number;
  matchPct: number;
  note?: string | null;
}

function groupByColumn(rows: ColumnMetricRow[]): ColumnGroup[] {
  const order: string[] = [];
  const groups = new Map<string, ColumnMetricRow[]>();
  for (const row of rows) {
    if (!groups.has(row.column)) {
      groups.set(row.column, []);
      order.push(row.column);
    }
    groups.get(row.column)!.push(row);
  }
  return order.map((column) => {
    const columnRows = groups.get(column)!;
    const note = columnRows.find((r) => r.note)?.note;
    const totalMetrics = columnRows.length;
    const failCount = columnRows.filter((r) => r.match === false).length;
    const passedMetrics = totalMetrics - failCount;
    const matchPct = note || !columnRows.length
      ? 0
      : Math.round((passedMetrics / totalMetrics) * 100);
    return {
      column,
      columnType: columnRows.find((r) => r.column_type)?.column_type,
      rows: columnRows,
      totalMetrics,
      passedMetrics,
      failCount,
      matchPct,
      note,
    };
  });
}

/** pass (>=90%) / warn (50-89%) / fail (<50%) — same thresholds StatusChip uses elsewhere. */
function matchTier(pct: number): "pass" | "warn" | "fail" {
  if (pct >= 90) return "pass";
  if (pct >= 50) return "warn";
  return "fail";
}

function humanizeMetric(metric: string | null | undefined, metricKey: string | null | undefined): string {
  const raw = metric?.trim() || metricKey?.trim() || "Unknown metric";
  if (raw !== "Unknown metric") return raw;
  return raw;
}

export function ColumnLayer({ data, aiEnabled, openaiModel }: ColumnLayerProps) {
  const rows = data?.report_rows || [];
  const groups = useMemo(() => groupByColumn(rows), [rows]);
  const [selected, setSelected] = useState<string>("");

  const selectedGroup = groups.find((g) => g.column === selected) ?? null;

  const mismatchRows = (selectedGroup?.rows ?? [])
    .filter((r) => r.match === false)
    .map((r) => ({
      id: r.metric_key ?? "",
      metric: r.metric,
      purpose: r.purpose,
      source: r.source,
      target: r.target,
      delta: r.delta,
    }));
  const actionsState = useLayerActions(
    `column:${selected}`,
    mismatchRows,
    aiEnabled,
    openaiModel,
  );

  if (!rows.length) {
    return (
      <div className="layer">
        <p className="hint">
          No numeric, string, date, or boolean columns detected on either table — nothing to
          profile.
        </p>
      </div>
    );
  }

  const comparableGroups = groups.filter((g) => !g.note);
  const comparableRows = rows.filter((r) => r.match !== null);
  const matchedRowCount = comparableRows.filter((r) => r.match === true).length;
  const overallMatchPct =
    comparableRows.length > 0
      ? Math.round((matchedRowCount / comparableRows.length) * 100)
      : 0;

  const fullyMatchingColumns = comparableGroups.filter((g) => g.failCount === 0).length;
  const oneSidedColumns = groups.length - comparableGroups.length;
  const metricCatalog = useMemo(() => {
    const seen = new Set<string>();
    const items: Array<{ key: string; metric: string; purpose: string | null; type: string | undefined }> = [];
    for (const row of rows) {
      const metric = humanizeMetric(row.metric, row.metric_key);
      const key = `${row.column_type ?? ""}::${row.metric_key ?? metric}`;
      if (seen.has(key)) continue;
      seen.add(key);
      items.push({
        key,
        metric,
        purpose: row.purpose ?? null,
        type: row.column_type,
      });
    }
    return items.sort((a, b) => a.metric.localeCompare(b.metric));
  }, [rows]);

  // Worst-matching columns first, so problem columns are visible without scrolling.
  const sortedByMatch = [...comparableGroups].sort((a, b) => a.matchPct - b.matchPct);
  const buckets: { key: "fail" | "warn" | "pass"; label: string; columns: ColumnGroup[] }[] = [
    { key: "fail", label: "Critical match (<50%)", columns: [] },
    { key: "warn", label: "Warning match (50-89%)", columns: [] },
    { key: "pass", label: "Good match (≥90%)", columns: [] },
  ];
  for (const g of sortedByMatch) {
    buckets.find((b) => b.key === matchTier(g.matchPct))!.columns.push(g);
  }

  return (
    <div className="layer">
      <div className="layer-toolbar">
        <div className="layer-toolbar-summary">
          <p className="layer-status">
            Metrics passed:{" "}
            <StatusChip
              status={matchTier(overallMatchPct)}
              label={`${matchedRowCount}/${comparableRows.length}`}
            />
          </p>
          <span className="metric-catalog-helper">
            Expand to see every metric used in this validation.
          </span>
        </div>
        <details className="metric-catalog">
          <summary>
            <span>View metrics calculated</span>
            <span className="metric-catalog-count">{metricCatalog.length}</span>
          </summary>
          <div className="metric-catalog-body">
            <ul className="metric-catalog-list">
              {metricCatalog.map((item) => (
                <li key={item.key} className="metric-catalog-item">
                  <div className="metric-catalog-name-row">
                    <strong>{item.metric}</strong>
                    {item.type ? <span className="type-tag">{item.type}</span> : null}
                  </div>
                  {item.purpose ? <span className="metric-catalog-purpose">{item.purpose}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        </details>
      </div>
      <div className="stat-row">
        <div className="stat-tile">
          <span className="stat-tile-value">
            {fullyMatchingColumns}/{comparableGroups.length}
          </span>
          <span className="stat-tile-label">
            columns with all metrics passing
          </span>
        </div>
        {oneSidedColumns > 0 ? (
          <div className="stat-tile">
            <span className="stat-tile-value">{oneSidedColumns}</span>
            <span className="stat-tile-label">column{oneSidedColumns === 1 ? "" : "s"} present on only one side</span>
          </div>
        ) : null}
      </div>

      <div className="match-buckets">
        {buckets
          .filter((b) => b.columns.length > 0)
          .map((b) => (
            <details key={b.key} className={`match-bucket match-bucket-${b.key}`}>
              <summary className="match-bucket-summary">
                <span>{b.label}</span>
                <span className="match-bucket-count">{b.columns.length} column{b.columns.length === 1 ? "" : "s"}</span>
              </summary>
              <ul className="match-bucket-list">
                {b.columns.map((g) => (
                  <li
                    key={g.column}
                    className={g.column === selected ? "match-bucket-item-selected" : undefined}
                    onClick={() => setSelected(g.column)}
                  >
                    <span>
                      <code>{g.column}</code>
                      {g.columnType ? <span className="type-tag">{g.columnType}</span> : null}
                    </span>
                    <span className="match-bucket-pct">
                      {g.passedMetrics}/{g.totalMetrics}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          ))}
      </div>

      <SearchableSelectField
        className="column-picker"
        label="Column"
        value={selected}
        options={groups.map((g) => g.column)}
        onChange={setSelected}
        emptyLabel="Select a column to see its metrics"
        formatOption={(col) => {
          const g = groups.find((group) => group.column === col);
          if (!g) return col;
          return `${g.column}${g.columnType ? ` [${g.columnType}]` : ""}${
            g.note ? "" : ` (${g.passedMetrics}/${g.totalMetrics} passed)`
          }`;
        }}
      />

      {selectedGroup ? (
        selectedGroup.note ? (
          <p className="hint">{selectedGroup.note}</p>
        ) : (
          <div className="table-scroll">
            <h4>
              <code>{selectedGroup.column}</code>
              {selectedGroup.columnType ? (
                <span className="type-tag">{selectedGroup.columnType}</span>
              ) : null}
            </h4>
            <table>
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Purpose</th>
                  <th>Source</th>
                  <th>Target</th>
                  <th>Delta</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {selectedGroup.rows.map((row) => (
                  <tr key={`${row.column}-${row.metric_key}`}>
                    <td>
                      <strong>{row.metric}</strong>
                    </td>
                    <td className="muted">{row.purpose}</td>
                    <td>
                      <code>{formatCell(row.source)}</code>
                    </td>
                    <td>
                      <code>{formatCell(row.target)}</code>
                    </td>
                    <td>
                      <code>{formatCell(row.delta)}</code>
                    </td>
                    <td>
                      <StatusChip status={matchToStatus(row.match)} />
                    </td>
                    <td>
                      <ActionCell
                        action={row.metric_key ? actionsState.actions[row.metric_key] : undefined}
                        loading={
                          aiEnabled && actionsState.status === "loading" && row.match === false
                        }
                        applicable={aiEnabled && row.match === false}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : null}
    </div>
  );
}
