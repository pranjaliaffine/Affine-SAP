import { SearchableSelectField } from "./SearchableSelectField";

/** Frontend-only mock of a multi-source connection picker (SAP HANA, SAP BW,
 * Oracle, local file, ...). Selecting a non-HANA source is purely cosmetic —
 * the backend only ever validates SAP HANA <-> SAP HANA, so the actual
 * comparison flow below is unaffected by this panel's selection. */
export interface DataSourceOption {
  id: string;
  label: string;
  live: boolean;
}

export const DATA_SOURCE_OPTIONS: DataSourceOption[] = [
  { id: "hana", label: "SAP HANA", live: true },
  { id: "bw", label: "SAP BW / BW4HANA", live: false },
  { id: "oracle", label: "Oracle Database", live: false },
  { id: "postgres", label: "PostgreSQL", live: false },
  { id: "snowflake", label: "Snowflake", live: false },
  { id: "local", label: "Local File (CSV / Excel)", live: false },
];

interface SystemConfigPanelProps {
  sourceSystem: string;
  targetSystem: string;
  onSourceSystem: (id: string) => void;
  onTargetSystem: (id: string) => void;
}

function SourceSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (id: string) => void;
}) {
  const selected = DATA_SOURCE_OPTIONS.find((o) => o.id === value);
  return (
    <SearchableSelectField
      label={label}
      value={value}
      options={DATA_SOURCE_OPTIONS.map((opt) => opt.id)}
      onChange={onChange}
      emptyLabel="Select a system"
      formatOption={(id) => {
        const opt = DATA_SOURCE_OPTIONS.find((o) => o.id === id);
        return opt ? `${opt.label}${opt.live ? "" : " (preview)"}` : id;
      }}
      hint={
        selected && !selected.live
          ? "Preview only — live comparisons currently run on SAP HANA ↔ SAP HANA."
          : undefined
      }
    />
  );
}

export function SystemConfigPanel({
  sourceSystem,
  targetSystem,
  onSourceSystem,
  onTargetSystem,
}: SystemConfigPanelProps) {
  const anyPreview =
    DATA_SOURCE_OPTIONS.find((o) => o.id === sourceSystem)?.live === false ||
    DATA_SOURCE_OPTIONS.find((o) => o.id === targetSystem)?.live === false;

  const sourceLabel =
    DATA_SOURCE_OPTIONS.find((o) => o.id === sourceSystem)?.label ?? "Source";
  const targetLabel =
    DATA_SOURCE_OPTIONS.find((o) => o.id === targetSystem)?.label ?? "Target";

  return (
    <details className="system-config" open>
      <summary>
        <span className="system-config-chevron" aria-hidden="true">
          <ChevronIcon />
        </span>
        <span className="system-config-summary">
          <span className="system-config-title">System connections</span>
          <span className="system-config-route" aria-label={`${sourceLabel} to ${targetLabel}`}>
            <span className="system-config-route-end">{sourceLabel}</span>
            <span className="system-config-route-arrow" aria-hidden="true">
              →
            </span>
            <span className="system-config-route-end">{targetLabel}</span>
          </span>
        </span>
        <span className="system-config-trail" aria-hidden="true" />
      </summary>
      <div className="system-config-body">
        <div className="grid-2">
          <SourceSelect label="Source system" value={sourceSystem} onChange={onSourceSystem} />
          <SourceSelect label="Target system" value={targetSystem} onChange={onTargetSystem} />
        </div>
        {anyPreview ? (
          <p className="hint">
            Additional connectors are shown for planning purposes. Selecting one does not change
            how validation runs below — that always executes against the configured SAP HANA
            connection.
          </p>
        ) : null}
      </div>
    </details>
  );
}

function ChevronIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M8 10l4 4 4-4"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
