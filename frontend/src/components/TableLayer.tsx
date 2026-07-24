import type { TableLevelValidation } from "../types";
import { formatCell } from "../lib/format";
import { useLayerActions } from "../lib/useLayerActions";
import { ActionCell } from "./ActionCell";
import { StatusChip, matchToStatus } from "./StatusChip";

interface TableLayerProps {
  data: TableLevelValidation;
  aiEnabled: boolean;
  openaiModel: string;
}

export function TableLayer({ data, aiEnabled, openaiModel }: TableLayerProps) {
  const rows = data.metrics_report_table || [];
  const failCount = rows.filter((r) => r.match === false).length;

  const mismatchRows = rows
    .filter((r) => r.match === false)
    .map((r) => ({
      id: r.metric_key,
      metric: r.metric,
      purpose: r.purpose,
      source: r.source,
      target: r.target,
      delta: r.delta,
    }));
  const actionsState = useLayerActions("table", mismatchRows, aiEnabled, openaiModel);

  return (
    <div className="layer">
      <p className="layer-status">
        Metrics with mismatch:{" "}
        <StatusChip
          status={failCount ? "fail" : "pass"}
          label={failCount ? `${failCount} mismatch${failCount === 1 ? "" : "es"}` : "All match"}
        />
      </p>
      {data.data_source ? (
        <p className="hint">Data source: {data.data_source}</p>
      ) : null}
      {actionsState.status === "error" ? (
        <p className="hint catalog-error">Actions: {actionsState.error}</p>
      ) : null}

      <div className="table-scroll">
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
            {rows.map((row) => (
              <tr key={row.metric_key}>
                <td>
                  <strong>{row.metric}</strong>
                  {row.note ? <div className="hint">{row.note}</div> : null}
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
                    action={actionsState.actions[row.metric_key]}
                    loading={aiEnabled && actionsState.status === "loading" && row.match === false}
                    applicable={aiEnabled && row.match === false}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
