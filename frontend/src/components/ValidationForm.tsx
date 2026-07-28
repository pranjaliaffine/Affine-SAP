import { useEffect, useRef, useState } from "react";
import { fetchColumnSuggestions, fetchSchemas, fetchTables } from "../api";
import type { FormDefaults, ValidatePayload } from "../types";
import { useFetch } from "../lib/useFetch";
import { SearchableSelectField } from "./SearchableSelectField";

interface ValidationFormProps {
  value: ValidatePayload;
  defaultsMeta: Pick<FormDefaults, "hana_configured" | "openai_configured"> | null;
  loading: boolean;
  onChange: (next: ValidatePayload) => void;
  onSubmit: () => void;
}

function Field({
  label,
  value,
  onChange,
  placeholder,
  required,
  disabled,
  type = "text",
  min,
}: {
  label: string;
  value: string | number;
  onChange: (v: string) => void;
  placeholder?: string;
  required?: boolean;
  disabled?: boolean;
  type?: "text" | "number";
  min?: number;
}) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <input
        type={type}
        required={required}
        value={value}
        min={min}
        disabled={disabled}
        placeholder={placeholder}
        autoComplete="off"
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

/** Closed-by-default checklist dropdown — looks like a single-line SelectField
 * (same height/border as Schema/Table) instead of an always-expanded native
 * multi-select listbox, while still allowing 0..N selections. */
function MultiSelectField({
  label,
  values,
  options,
  onChange,
  disabled,
  loading,
  emptyLabel,
  hint,
}: {
  label: string;
  values: string[];
  options: string[];
  onChange: (vals: string[]) => void;
  disabled?: boolean;
  loading?: boolean;
  emptyLabel: string;
  hint?: string;
}) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const opts = Array.from(new Set([...options, ...values]));
  const isDisabled = Boolean(disabled || loading || opts.length === 0);

  useEffect(() => {
    if (!open) return;

    const onPointerDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    if (isDisabled) setOpen(false);
  }, [isDisabled]);

  const toggle = (opt: string) => {
    onChange(values.includes(opt) ? values.filter((v) => v !== opt) : [...values, opt]);
  };

  const summary = values.length
    ? values.join(", ")
    : loading
      ? "Loading…"
      : opts.length === 0
        ? emptyLabel
        : "None selected";

  return (
    <div className="field">
      <span className="field-label">{label}</span>
      <div
        className={open ? "check-dropdown check-dropdown-open" : "check-dropdown"}
        ref={containerRef}
      >
        <button
          type="button"
          className="select-input check-dropdown-trigger"
          disabled={isDisabled}
          aria-haspopup="listbox"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <span className="check-dropdown-summary">{summary}</span>
        </button>
        {open ? (
          <div className="check-dropdown-panel" role="listbox" aria-multiselectable="true" aria-label={label}>
            {opts.map((opt) => {
              const selected = values.includes(opt);
              return (
                <div
                  key={opt}
                  role="option"
                  aria-selected={selected}
                  className={
                    selected
                      ? "check-dropdown-option check-dropdown-option-selected"
                      : "check-dropdown-option"
                  }
                  onMouseDown={(e) => {
                    e.preventDefault();
                    toggle(opt);
                  }}
                >
                  <input type="checkbox" checked={selected} readOnly tabIndex={-1} />
                  <span>{opt}</span>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
      {hint ? <span className="hint">{hint}</span> : null}
    </div>
  );
}

function SideCard({
  title,
  schema,
  table,
  schemas,
  tables,
  schemasLoading,
  tablesLoading,
  onSchema,
  onTable,
}: {
  title: string;
  schema: string;
  table: string;
  schemas: string[];
  tables: string[];
  schemasLoading: boolean;
  tablesLoading: boolean;
  onSchema: (v: string) => void;
  onTable: (v: string) => void;
}) {
  return (
    <div className="side-card">
      <h2 className="side-card-title">{title}</h2>
      <SearchableSelectField
        label="Schema"
        value={schema}
        options={schemas}
        onChange={onSchema}
        loading={schemasLoading}
        emptyLabel="Select schema"
      />
      <SearchableSelectField
        label="Table"
        value={table}
        options={tables}
        onChange={onTable}
        disabled={!schema}
        loading={tablesLoading}
        emptyLabel={schema ? "Select table (optional)" : "Select schema first"}
      />
    </div>
  );
}

function SwapIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M7 8h11M18 8l-3-3M18 8l-3 3M17 16H6M6 16l3-3M6 16l3 3"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function PlayIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.7" />
      <path d="M10 8.8v6.4L16 12 10 8.8z" fill="currentColor" />
    </svg>
  );
}

function useSchemaCatalog() {
  const { data: schemas, loading, error } = useFetch(
    fetchSchemas,
    [],
    [] as string[],
    "Could not load schemas",
  );
  return { schemas, loading, error };
}

function useTablesForSchema(schema: string) {
  const name = schema.trim();
  const { data: tables, loading, error } = useFetch(
    name ? () => fetchTables(name) : null,
    [name],
    [] as string[],
    "Could not load tables",
  );
  return { tables, loading, error };
}

function useColumnSuggestions(
  sourceSchema: string,
  sourceTable: string,
  targetSchema: string,
  targetTable: string,
) {
  const ready = Boolean(sourceSchema && sourceTable && targetSchema && targetTable);
  return useFetch(
    ready ? () => fetchColumnSuggestions(sourceSchema, sourceTable, targetSchema, targetTable) : null,
    [sourceSchema, sourceTable, targetSchema, targetTable],
    null,
    "Could not load column suggestions",
  );
}

export function ValidationForm({
  value,
  defaultsMeta,
  loading,
  onChange,
  onSubmit,
}: ValidationFormProps) {
  const set = <K extends keyof ValidatePayload>(key: K, v: ValidatePayload[K]) => {
    onChange({ ...value, [key]: v });
  };

  const hasBothTables = Boolean(value.source_table && value.target_table);
  const hasOnlyOneTable = Boolean(value.source_table) !== Boolean(value.target_table);
  const { schemas, loading: schemasLoading, error: schemasError } = useSchemaCatalog();
  const sourceTables = useTablesForSchema(value.source_schema);
  const targetTables = useTablesForSchema(value.target_schema);
  const columnSuggestions = useColumnSuggestions(
    value.source_schema,
    value.source_table,
    value.target_schema,
    value.target_table,
  );

  const pairKey = `${value.source_schema}.${value.source_table}::${value.target_schema}.${value.target_table}`;
  const appliedPairRef = useRef<string | null>(null);

  useEffect(() => {
    if (!hasBothTables) return;
    if (!columnSuggestions.data) return;
    if (appliedPairRef.current === pairKey) return;
    appliedPairRef.current = pairKey;

    // Only replace a field if it's empty, or if its current value refers to
    // column(s) that are no longer offered for this table pair (e.g. leftover
    // from a previous pair, or no longer eligible/date-typed). A non-empty
    // value already valid for this pair — even one from an .env default with
    // no formal HANA primary key — is left alone rather than being clobbered
    // by a catalog-PK-only suggestion.
    // Prefer NOT-NULL key-eligible columns; fall back to type-eligible-only
    // when a table has none (e.g. no column is declared NOT NULL in HANA
    // even though it's used as a business key) so the picker isn't empty.
    const keyOptions = columnSuggestions.data.key_eligible_columns.length
      ? columnSuggestions.data.key_eligible_columns
      : columnSuggestions.data.key_type_eligible_columns;
    const keyEligibleColumns = new Set(keyOptions);
    const dateColumns = new Set(columnSuggestions.data.source_date_columns);

    const currentKey = value.key_columns.split(",")[0]?.trim() ?? "";
    const keyStillValid = Boolean(currentKey) && keyEligibleColumns.has(currentKey);
    const nextKeys = keyStillValid
      ? currentKey
      : columnSuggestions.data.suggested_key_columns[0] ?? "";

    const currentDates = value.date_column
      .split(",")
      .map((c) => c.trim())
      .filter(Boolean);
    const datesStillValid =
      currentDates.length > 0 && currentDates.every((c) => dateColumns.has(c));
    const nextDate = datesStillValid
      ? value.date_column
      : columnSuggestions.data.suggested_date_column || "";

    if (nextKeys !== value.key_columns || nextDate !== value.date_column) {
      onChange({ ...value, key_columns: nextKeys, date_column: nextDate });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [columnSuggestions.data, pairKey, hasBothTables]);

  const swapSides = () => {
    onChange({
      ...value,
      source_schema: value.target_schema,
      source_table: value.target_table,
      target_schema: value.source_schema,
      target_table: value.source_table,
    });
  };

  const onSourceSchema = (schema: string) => {
    onChange({ ...value, source_schema: schema, source_table: "" });
  };

  const onTargetSchema = (schema: string) => {
    onChange({ ...value, target_schema: schema, target_table: "" });
  };

  const catalogHint =
    schemasError ||
    ((sourceTables.error || targetTables.error || (hasBothTables ? columnSuggestions.error : null)) ||
      null);

  const modeHint = hasBothTables
    ? "Table validation mode: both tables selected. This runs schema, table-level, and column-level validations for that pair."
    : "Schema comparison mode: select only schemas to compare all matching tables. Add both tables any time to switch to table validation.";

  const tableSelectionHint = hasOnlyOneTable
    ? "Choose both tables for table validation, or clear the single table selection to run schema comparison."
    : null;

  // Schema/Table are now custom dropdowns (not native <select required>), so
  // "required" is enforced here instead of via HTML5 form validation.
  const canSubmit = Boolean(value.source_schema && value.target_schema && !hasOnlyOneTable);

  return (
    <form
      className="form-panel"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <p className="hint mode-hint">{modeHint}</p>

      <div className="compare-row">
        <SideCard
          title="Source"
          schema={value.source_schema}
          table={value.source_table}
          schemas={schemas}
          tables={sourceTables.tables}
          schemasLoading={schemasLoading}
          tablesLoading={sourceTables.loading}
          onSchema={onSourceSchema}
          onTable={(v) => set("source_table", v)}
        />

        <button
          type="button"
          className="swap-btn"
          onClick={swapSides}
          title="Swap source and target"
          aria-label="Swap source and target"
        >
          <SwapIcon />
        </button>

        <SideCard
          title="Target"
          schema={value.target_schema}
          table={value.target_table}
          schemas={schemas}
          tables={targetTables.tables}
          schemasLoading={schemasLoading}
          tablesLoading={targetTables.loading}
          onSchema={onTargetSchema}
          onTable={(v) => set("target_table", v)}
        />
      </div>

      {catalogHint ? (
        <p className="hint catalog-error" role="status">
          Catalog: {catalogHint}
        </p>
      ) : null}

      {tableSelectionHint ? (
        <p className="hint catalog-error" role="status">
          {tableSelectionHint}
        </p>
      ) : null}

      {hasBothTables ? (
      <details className="advanced-panel" open>
        <summary>Validation options</summary>
        <div className="advanced-body">
          <div className="grid-2">
            <SearchableSelectField
              label="Primary / business key column"
              value={value.key_columns.split(",")[0]?.trim() ?? ""}
              options={
                (columnSuggestions.data
                  ? columnSuggestions.data.key_eligible_columns.length
                    ? columnSuggestions.data.key_eligible_columns
                    : columnSuggestions.data.key_type_eligible_columns
                  : null) ??
                (value.key_columns ? value.key_columns.split(",").map((c) => c.trim()) : [])
              }
              onChange={(v) => set("key_columns", v)}
              disabled={!value.source_table || !value.target_table}
              loading={columnSuggestions.loading}
              emptyLabel={
                value.source_table && value.target_table
                  ? "No key-eligible columns found"
                  : "Select both tables first"
              }
              hint={
                columnSuggestions.data && !columnSuggestions.data.key_eligible_columns.length
                  ? "No column is declared NOT NULL on both tables — showing all key-eligible columns instead."
                  : "Column common to both tables that is NOT NULL and can be a primary key; primary key is pre-selected."
              }
            />
            <MultiSelectField
              label="Date column"
              values={value.date_column
                .split(",")
                .map((c) => c.trim())
                .filter(Boolean)}
              options={
                columnSuggestions.data?.source_date_columns ??
                (value.date_column ? value.date_column.split(",").map((c) => c.trim()) : [])
              }
              onChange={(vals) => set("date_column", vals.join(", "))}
              disabled={!value.source_table || !value.target_table}
              loading={columnSuggestions.loading}
              emptyLabel={
                value.source_table && value.target_table
                  ? "No date-typed column found on source"
                  : "Select both tables first"
              }
              hint="Date/timestamp-typed columns on the source table (target isn't checked — a missing column on target is reported per row)."
            />
            <Field
              label="Load timestamp column"
              value={value.load_timestamp_column}
              onChange={(v) => set("load_timestamp_column", v)}
              placeholder="(optional)"
            />
            <Field
              label="Checksum max rows"
              type="number"
              min={1}
              value={value.checksum_max_rows}
              onChange={(v) => set("checksum_max_rows", Number(v) || 1)}
              disabled={!value.enable_checksum}
            />
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={value.enable_checksum}
                onChange={(e) => set("enable_checksum", e.target.checked)}
              />
              Enable checksum
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={value.include_string_char_metrics}
                onChange={(e) => set("include_string_char_metrics", e.target.checked)}
              />
              Include string character-class metrics (Layer 3, slower on large tables)
            </label>
            <Field
              label="OpenAI model"
              value={value.openai_model}
              onChange={(v) => set("openai_model", v)}
              placeholder="gpt-5"
            />
          </div>
          <p className="hint">
            The AI summary is generated on demand when you expand the AI Summary section below the
            results — it's not part of this run.
          </p>
          <p className="hint">
            String character-class metrics (special/numeric/alpha-only, mixed, case) use row-by-row
            regex and measured as the dominant cost of Layer 3 on wide/large tables — off by default;
            other string metrics (null/blank/distinct/length/whitespace) are unaffected either way.
          </p>
          <p className="hint">
            HANA credentials stay in <code>.env</code>
            {defaultsMeta
              ? ` — HANA ${defaultsMeta.hana_configured ? "configured" : "missing"}, OpenAI ${
                  defaultsMeta.openai_configured ? "configured" : "missing"
                }.`
              : "."}
          </p>
        </div>
      </details>
      ) : (
        <p className="hint" style={{ marginTop: 14 }}>
          HANA credentials stay in <code>.env</code>
          {defaultsMeta
            ? ` — HANA ${defaultsMeta.hana_configured ? "configured" : "missing"}.`
            : "."}{" "}
          Large schemas may take longer — each matched table is compared at the column/PK level.
        </p>
      )}

      <div className="form-actions">
        <button type="submit" className="btn-primary" disabled={loading || !canSubmit}>
          <PlayIcon />
          {loading
            ? hasBothTables
              ? "Running validation…"
              : "Comparing schemas…"
            : hasBothTables
              ? "Run Validation"
              : "Compare Schemas"}
        </button>
      </div>
    </form>
  );
}
