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
    return {
      column,
      columnType: columnRows.find((r) => r.column_type)?.column_type,
      rows: columnRows,
      totalMetrics,
      passedMetrics,
      failCount,
      note,
    };
  });
}

function columnPasses(group: ColumnGroup): boolean {
  return !group.note && group.failCount === 0;
}

function humanizeMetric(metric: string | null | undefined, metricKey: string | null | undefined): string {
  const raw = metric?.trim() || metricKey?.trim() || "Unknown metric";
  return raw;
}

function MetricInfoButton({
  items,
}: {
  items: Array<{ key: string; metric: string; purpose: string | null; type: string | undefined }>;
}) {
  return (
    <div className="metric-info">
      <button
        type="button"
        className="metric-info-btn"
        aria-label={`${items.length} metrics calculated — hover to view`}
      >
        i
      </button>
      <div className="metric-info-popover" role="tooltip">
        <p className="metric-info-popover-title">Metrics calculated ({items.length})</p>
        <ul className="metric-info-popover-list">
          {items.map((item) => (
            <li key={item.key} className="metric-info-popover-item">
              <span className="metric-info-popover-name">
                {item.metric}
                {item.type ? <span className="type-tag">{item.type}</span> : null}
              </span>
              {item.purpose ? <span className="metric-info-popover-purpose">{item.purpose}</span> : null}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function PassedMetricsPreview({ group }: { group: ColumnGroup }) {
  const passedItems = group.rows
    .filter((row) => row.match === true)
    .map((row) => ({
      key: `${group.column}-${row.metric_key ?? row.metric}`,
      metric: humanizeMetric(row.metric, row.metric_key),
    }));

  return (
    <div
      className="metric-preview"
      onClick={(event) => event.stopPropagation()}
      onMouseDown={(event) => event.stopPropagation()}
    >
      <span className="metric-preview-summary">
        {group.passedMetrics} of {group.totalMetrics} metrics passed
      </span>
      {passedItems.length > 0 ? (
        <>
          <button
            type="button"
            className="metric-preview-btn"
            aria-label={`View ${passedItems.length} passed metrics for ${group.column}`}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
              <path
                d="M1.5 12s3.9-6.5 10.5-6.5S22.5 12 22.5 12s-3.9 6.5-10.5 6.5S1.5 12 1.5 12Z"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" strokeWidth="1.8" />
            </svg>
          </button>
          <div className="metric-preview-popover" role="tooltip">
            <p className="metric-preview-title">Passed metrics ({passedItems.length})</p>
            <ul className="metric-preview-list">
              {passedItems.map((item) => (
                <li key={item.key} className="metric-preview-item">
                  <span className="metric-preview-name">{item.metric}</span>
                </li>
              ))}
            </ul>
          </div>
        </>
      ) : null}
    </div>
  );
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
  const passColumns = comparableGroups
    .filter(columnPasses)
    .sort((a, b) => a.column.localeCompare(b.column));
  const failColumns = comparableGroups
    .filter((g) => !columnPasses(g))
    .sort((a, b) => b.failCount - a.failCount || a.column.localeCompare(b.column));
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

  const buckets: { key: "pass" | "fail"; label: string; columns: ColumnGroup[]; defaultOpen?: boolean }[] = [
    { key: "fail", label: "Fail", columns: failColumns, defaultOpen: failColumns.length > 0 },
    { key: "pass", label: "Pass", columns: passColumns },
  ];

  return (
    <div className="layer">
      <div className="layer-toolbar column-layer-toolbar">
        <p className="layer-status">Metrics passed</p>
        <MetricInfoButton items={metricCatalog} />
      </div>

      <div className="stat-row">
        <div className="stat-tile stat-tile-pass">
          <span className="stat-tile-value">
            {passColumns.length}
            <span className="stat-tile-value-of"> / {comparableGroups.length}</span>
          </span>
          <span className="stat-tile-label">columns with all metrics passing</span>
        </div>
        {oneSidedColumns > 0 ? (
          <div className="stat-tile stat-tile-neutral">
            <span className="stat-tile-value">{oneSidedColumns}</span>
            <span className="stat-tile-label">
              column{oneSidedColumns === 1 ? "" : "s"} present on only one side
            </span>
          </div>
        ) : null}
      </div>

      <div className="match-buckets">
        {buckets
          .filter((b) => b.columns.length > 0)
          .map((b) => (
            <details
              key={b.key}
              className={`match-bucket match-bucket-${b.key}`}
              open={b.defaultOpen}
            >
              <summary className="match-bucket-summary">
                <span>{b.label}</span>
                <span className="match-bucket-count">
                  {b.columns.length} column{b.columns.length === 1 ? "" : "s"}
                </span>
              </summary>
              <ul className="match-bucket-list">
                {b.columns.map((g) => (
                  <li
                    key={g.column}
                    className={g.column === selected ? "match-bucket-item-selected" : undefined}
                    onClick={() => setSelected(g.column)}
                  >
                    <span className="match-bucket-col">
                      <code>{g.column}</code>
                      {g.columnType ? <span className="type-tag">{g.columnType}</span> : null}
                    </span>
                    <PassedMetricsPreview group={g} />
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
          if (g.note) return `${g.column} (one-sided)`;
          return `${g.column}${g.columnType ? ` · ${g.columnType}` : ""} · ${g.passedMetrics}/${g.totalMetrics} metrics passed`;
        }}
      />

      {selectedGroup ? (
        selectedGroup.note ? (
          <p className="hint">{selectedGroup.note}</p>
        ) : (
          <div className="table-scroll">
            <div className="column-detail-header">
              <h4>
                <code>{selectedGroup.column}</code>
                {selectedGroup.columnType ? (
                  <span className="type-tag">{selectedGroup.columnType}</span>
                ) : null}
              </h4>
              <PassedMetricsPreview group={selectedGroup} />
            </div>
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
