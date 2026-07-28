import { useEffect, useRef, useState } from "react";
import { ApiError, fetchDefaults, runSchemaInventory, runValidation } from "./api";
import { ReportView } from "./components/ReportView";
import { SchemaInventoryView } from "./components/SchemaInventoryView";
import { DATA_SOURCE_OPTIONS, SystemConfigPanel } from "./components/SystemConfigPanel";
import { ValidationForm } from "./components/ValidationForm";
import { beginRunUsage, buildRunUsageKey, resetRunUsage } from "./lib/sessionUsage";
import type {
  FormDefaults,
  SchemaInventoryResult,
  ValidatePayload,
  ValidationResult,
} from "./types";
import "./App.css";

const EMPTY_FORM: ValidatePayload = {
  source_schema: "",
  source_table: "",
  target_schema: "",
  target_table: "",
  key_columns: "",
  date_column: "",
  load_timestamp_column: "",
  enable_checksum: false,
  checksum_max_rows: 500_000,
  include_string_char_metrics: false,
  openai_model: "gpt-5",
};

export default function App() {
  const [form, setForm] = useState<ValidatePayload>(EMPTY_FORM);
  const [meta, setMeta] = useState<Pick<
    FormDefaults,
    "hana_configured" | "openai_configured"
  > | null>(null);
  const [loading, setLoading] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const [result, setResult] = useState<ValidationResult | null>(null);
  const [schemaResult, setSchemaResult] = useState<SchemaInventoryResult | null>(null);
  // The exact payload used for the current result — layer 2/3 lazy fetches
  // reuse this, not the live form state (which may change before the next run).
  const [submittedPayload, setSubmittedPayload] = useState<ValidatePayload | null>(null);
  // Frontend-only preview of a multi-source connector picker — never sent to
  // the backend, which only ever validates SAP HANA <-> SAP HANA.
  const [sourceSystem, setSourceSystem] = useState("hana");
  const [targetSystem, setTargetSystem] = useState("hana");
  const tablesKeyRef = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const defaults = await fetchDefaults();
        if (cancelled) return;
        setForm({
          source_schema: defaults.source_schema,
          source_table: defaults.source_table,
          target_schema: defaults.target_schema,
          target_table: defaults.target_table,
          key_columns: defaults.key_columns,
          date_column: defaults.date_column,
          load_timestamp_column: defaults.load_timestamp_column,
          enable_checksum: defaults.enable_checksum,
          checksum_max_rows: defaults.checksum_max_rows,
          include_string_char_metrics: false,
          openai_model: defaults.openai_model,
        });
        setMeta({
          hana_configured: defaults.hana_configured,
          openai_configured: defaults.openai_configured,
        });
      } catch (err) {
        if (cancelled) return;
        setBootError(
          err instanceof Error
            ? err.message
            : "Could not load defaults. Is the API running?",
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Changing selected tables/schemas starts a fresh token tally for the next run.
  useEffect(() => {
    const key =
      form.source_table && form.target_table
        ? buildRunUsageKey(
            form.source_schema,
            form.source_table,
            form.target_schema,
            form.target_table,
          )
        : `schema::${form.source_schema}::${form.target_schema}`;
    if (tablesKeyRef.current === null) {
      tablesKeyRef.current = key;
      return;
    }
    if (tablesKeyRef.current === key) return;
    tablesKeyRef.current = key;
    resetRunUsage();
    setResult(null);
    setSchemaResult(null);
    setSubmittedPayload(null);
    setError(null);
  }, [
    form.source_schema,
    form.source_table,
    form.target_schema,
    form.target_table,
  ]);

  const onSubmit = async () => {
    setLoading(true);
    setError(null);
    setResult(null);
    setSchemaResult(null);
    resetRunUsage();
    try {
      const hasBothTables = Boolean(form.source_table.trim() && form.target_table.trim());
      if (!hasBothTables) {
        const sourceSchema = form.source_schema.trim();
        const targetSchema = form.target_schema.trim();
        const data = await runSchemaInventory(sourceSchema, targetSchema);
        beginRunUsage(`schema::${sourceSchema}::${targetSchema}::${data.run_timestamp}`);
        setSchemaResult(data);
        setSubmittedPayload({
          ...form,
          source_schema: sourceSchema,
          target_schema: targetSchema,
          source_table: "",
          target_table: "",
        });
      } else {
        const payload: ValidatePayload = {
          ...form,
          source_schema: form.source_schema.trim(),
          source_table: form.source_table.trim(),
          target_schema: form.target_schema.trim(),
          target_table: form.target_table.trim(),
          key_columns: form.key_columns.trim(),
          date_column: form.date_column.trim(),
          load_timestamp_column: form.load_timestamp_column.trim(),
          openai_model: form.openai_model.trim(),
        };
        const data = await runValidation(payload);
        beginRunUsage(
          buildRunUsageKey(
            payload.source_schema,
            payload.source_table,
            payload.target_schema,
            payload.target_table,
            data.run_timestamp,
          ),
        );
        setResult(data);
        setSubmittedPayload(payload);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ code: err.code, message: err.message });
      } else if (err instanceof Error) {
        setError({ code: "client", message: err.message });
      } else {
        setError({ code: "client", message: "Unexpected error" });
      }
    } finally {
      setLoading(false);
    }
  };

  const openTableFromInventory = (tableName: string) => {
    if (!schemaResult) return;
    const next: ValidatePayload = {
      ...form,
      source_schema: schemaResult.source_schema,
      target_schema: schemaResult.target_schema,
      source_table: tableName,
      target_table: tableName,
    };
    setForm(next);
    setSchemaResult(null);
    setResult(null);
    setSubmittedPayload(null);
    setError(null);
    resetRunUsage();
    // Auto-run table Layer 1 for the selected pair.
    void (async () => {
      setLoading(true);
      try {
        const payload: ValidatePayload = {
          ...next,
          key_columns: next.key_columns.trim(),
          date_column: next.date_column.trim(),
          load_timestamp_column: next.load_timestamp_column.trim(),
          openai_model: next.openai_model.trim(),
        };
        const data = await runValidation(payload);
        beginRunUsage(
          buildRunUsageKey(
            payload.source_schema,
            payload.source_table,
            payload.target_schema,
            payload.target_table,
            data.run_timestamp,
          ),
        );
        setResult(data);
        setSubmittedPayload(payload);
      } catch (err) {
        if (err instanceof ApiError) {
          setError({ code: err.code, message: err.message });
        } else if (err instanceof Error) {
          setError({ code: "client", message: err.message });
        } else {
          setError({ code: "client", message: "Unexpected error" });
        }
      } finally {
        setLoading(false);
      }
    })();
  };

  const sourceLabel = DATA_SOURCE_OPTIONS.find((o) => o.id === sourceSystem)?.label ?? "Source";
  const targetLabel = DATA_SOURCE_OPTIONS.find((o) => o.id === targetSystem)?.label ?? "Target";
  const hasBothTables = Boolean(form.source_table && form.target_table);
  const title =
    !hasBothTables
      ? sourceSystem === targetSystem
        ? `${sourceLabel} Schema Comparison`
        : `${sourceLabel} ↔ ${targetLabel} Schema Comparison`
      : sourceSystem === targetSystem
        ? `${sourceLabel} Table Validation`
        : `${sourceLabel} ↔ ${targetLabel} Table Validation`;

  return (
    <div className="app">
      <header className="app-header">
        <img
          className="app-logo"
          src="/affine-logo.png"
          alt="Affine"
          width={140}
          height={36}
        />
        <div className="app-header-text">
          <h1 className="app-brand">Data Migration Validation Platform</h1>
          <h2 className="app-context">{title}</h2>
          <p className="app-tagline">
            Compare schema and table-level metrics across databases.
          </p>
        </div>
      </header>

      <SystemConfigPanel
        sourceSystem={sourceSystem}
        targetSystem={targetSystem}
        onSourceSystem={setSourceSystem}
        onTargetSystem={setTargetSystem}
      />

      {bootError ? (
        <div className="banner banner-error" role="alert">
          <strong>API unavailable.</strong> {bootError}
        </div>
      ) : null}

      {error ? (
        <div className="banner banner-error" role="alert">
          <strong>{error.code}</strong> — {error.message}
        </div>
      ) : null}

      <ValidationForm
        value={form}
        defaultsMeta={meta}
        loading={loading}
        onChange={setForm}
        onSubmit={() => void onSubmit()}
      />

      {loading ? (
        <div className="banner banner-info">
          {!hasBothTables
            ? "Comparing schemas (table inventory + matched table schemas)…"
            : "Connecting to HANA and running validation…"}
        </div>
      ) : null}

      {schemaResult ? (
        <SchemaInventoryView result={schemaResult} onOpenTable={openTableFromInventory} />
      ) : null}

      {result && submittedPayload && hasBothTables ? (
        <ReportView
          result={result}
          payload={submittedPayload}
          openaiModel={submittedPayload.openai_model}
          aiConfigured={Boolean(meta?.openai_configured)}
        />
      ) : null}
    </div>
  );
}
