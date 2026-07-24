import { useEffect, useRef, useState } from "react";
import { ApiError, fetchAiSummary, fetchColumnLevel, fetchTableLevel } from "../api";
import type { AiState } from "../lib/aiState";
import { buildLlmCacheKey, getCachedLlmResponse, setCachedLlmResponse } from "../lib/llmResponseCache";
import { beginRunUsage, buildRunUsageKey, recordLlmUsage } from "../lib/sessionUsage";
import type {
  AiSummaryResponse,
  ColumnLevelValidation,
  TableLevelValidation,
  Timings,
  ValidatePayload,
  ValidationResult,
} from "../types";
import { Accordion } from "./Accordion";
import { AiSummary } from "./AiSummary";
import { ColumnLayer } from "./ColumnLayer";
import { SchemaLayer } from "./SchemaLayer";
import { SearchableSelectField } from "./SearchableSelectField";
import { SessionUsagePanel } from "./SessionUsagePanel";
import { TableLayer } from "./TableLayer";
import { TokenUsageBadge } from "./TokenUsageBadge";
import { ValidationBrief } from "./ValidationBrief";

interface ReportViewProps {
  result: ValidationResult;
  payload: ValidatePayload;
  openaiModel: string;
  aiConfigured: boolean;
}

type LayerKey = "schema" | "table" | "column";

const LAYER_OPTIONS: { key: LayerKey; label: string }[] = [
  { key: "schema", label: "Layer 1 – Schema Validation" },
  { key: "table", label: "Layer 2 – Table-Level Validation" },
  { key: "column", label: "Layer 3 – Column-Level Validation" },
];

interface LayerFetchState<T> {
  status: "idle" | "loading" | "ready" | "error";
  data: T | null;
  error?: string;
}

const IDLE = <T,>(): LayerFetchState<T> => ({ status: "idle", data: null });

function formatTimestamp(iso: string): string {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export function ReportView({ result, payload, openaiModel, aiConfigured }: ReportViewProps) {
  const [layer, setLayer] = useState<LayerKey | "">("");
  const [tableLevel, setTableLevel] = useState<LayerFetchState<TableLevelValidation>>(IDLE);
  const [columnLevel, setColumnLevel] = useState<LayerFetchState<ColumnLevelValidation>>(IDLE);
  const [tableTimings, setTableTimings] = useState<Timings | undefined>();
  const [columnTimings, setColumnTimings] = useState<Timings | undefined>();
  const [ai, setAi] = useState<AiState>({ status: "idle" });
  const generatedForRef = useRef<string | null>(null);

  // A new validation run invalidates any previously fetched layers/summary —
  // the user re-selects a layer to (re-)extract it for the new run. Token
  // usage is scoped to this run's selected tables.
  useEffect(() => {
    beginRunUsage(
      buildRunUsageKey(
        payload.source_schema,
        payload.source_table,
        payload.target_schema,
        payload.target_table,
        result.run_timestamp,
      ),
    );
    setLayer("");
    setTableLevel(IDLE());
    setColumnLevel(IDLE());
    setTableTimings(undefined);
    setColumnTimings(undefined);
    setAi({ status: "idle" });
    generatedForRef.current = null;
  }, [
    result.run_timestamp,
    payload.source_schema,
    payload.source_table,
    payload.target_schema,
    payload.target_table,
  ]);

  const ensureTableLevel = (): Promise<TableLevelValidation> => {
    if (tableLevel.data) return Promise.resolve(tableLevel.data);
    setTableLevel({ status: "loading", data: null });
    return fetchTableLevel(payload)
      .then((res) => {
        setTableLevel({ status: "ready", data: res.table_level_validation });
        setTableTimings(res.timings);
        return res.table_level_validation;
      })
      .catch((err) => {
        const message = err instanceof ApiError ? err.message : "Could not load Layer 2";
        setTableLevel({ status: "error", data: null, error: message });
        throw err;
      });
  };

  const ensureColumnLevel = (): Promise<ColumnLevelValidation> => {
    if (columnLevel.data) return Promise.resolve(columnLevel.data);
    setColumnLevel({ status: "loading", data: null });
    return fetchColumnLevel(payload)
      .then((res) => {
        setColumnLevel({ status: "ready", data: res.column_level_validation });
        setColumnTimings(res.timings);
        return res.column_level_validation;
      })
      .catch((err) => {
        const message = err instanceof ApiError ? err.message : "Could not load Layer 3";
        setColumnLevel({ status: "error", data: null, error: message });
        throw err;
      });
  };

  const onLayerChange = (next: LayerKey | "") => {
    setLayer(next);
    if (next === "table") ensureTableLevel().catch(() => undefined);
    if (next === "column") ensureColumnLevel().catch(() => undefined);
  };

  const generateAiSummary = async () => {
    if (generatedForRef.current === result.run_timestamp) return;
    generatedForRef.current = result.run_timestamp;
    setAi({ status: "loading" });
    const startedAt = performance.now();
    try {
      const [tableData, columnData] = await Promise.all([ensureTableLevel(), ensureColumnLevel()]);
      const combinedTableLevel = { ...tableData, column_level_validation: columnData };
      const cacheKey = buildLlmCacheKey(
        "ai-summary",
        openaiModel,
        result.schema_comparison,
        combinedTableLevel,
      );
      const cached = getCachedLlmResponse<AiSummaryResponse>(cacheKey);
      const res =
        cached ?? (await fetchAiSummary(result.schema_comparison, combinedTableLevel, openaiModel));
      if (!cached) {
        setCachedLlmResponse(cacheKey, res);
        recordLlmUsage(
          "ai_summary",
          res.token_usage,
          res.estimated_cost_usd,
          (performance.now() - startedAt) / 1000,
        );
      }
      setAi({
        status: "ready",
        text: res.ai_summary,
        usage: res.token_usage,
        cost: res.estimated_cost_usd,
      });
    } catch (err) {
      generatedForRef.current = null;
      setAi({
        status: "error",
        message: err instanceof ApiError ? err.message : "Could not generate AI summary",
      });
    }
  };

  const raw = {
    schema_comparison: result.schema_comparison,
    table_level_validation: tableLevel.data,
    column_level_validation: columnLevel.data,
    source: result.source,
    target: result.target,
  };

  return (
    <section className="report">
      <header className="report-header">
        <div>
          <h2>Validation report</h2>
          <p className="report-tables">
            <code>
              {result.source.schema}.{result.source.table}
            </code>
            <span className="vs">vs</span>
            <code>
              {result.target.schema}.{result.target.table}
            </code>
          </p>
          <p className="hint">Run at {formatTimestamp(result.run_timestamp)}</p>
        </div>
      </header>

      <ValidationBrief result={result} tableLevelValidation={tableLevel.data} />

      <SearchableSelectField
        className="layer-picker"
        label="Layer"
        value={layer}
        options={LAYER_OPTIONS.map((opt) => opt.key)}
        onChange={(v) => onLayerChange(v as LayerKey | "")}
        emptyLabel="Select a layer to extract and view"
        formatOption={(key) => LAYER_OPTIONS.find((opt) => opt.key === key)?.label ?? key}
      />

      <div className="layer-panel">
        {layer === "" ? (
          <p className="hint">Pick a layer above — its data is fetched only once selected.</p>
        ) : null}

        {layer === "schema" ? (
          <SchemaLayer
            data={result.schema_comparison}
            aiEnabled={aiConfigured}
            openaiModel={openaiModel}
          />
        ) : null}

        {layer === "table" ? (
          tableLevel.status === "loading" ? (
            <p className="hint">Extracting Layer 2…</p>
          ) : tableLevel.status === "error" ? (
            <p className="hint catalog-error">{tableLevel.error}</p>
          ) : tableLevel.data ? (
            <TableLayer data={tableLevel.data} aiEnabled={aiConfigured} openaiModel={openaiModel} />
          ) : null
        ) : null}

        {layer === "column" ? (
          columnLevel.status === "loading" ? (
            <p className="hint">Extracting Layer 3…</p>
          ) : columnLevel.status === "error" ? (
            <p className="hint catalog-error">{columnLevel.error}</p>
          ) : (
            <ColumnLayer
              data={columnLevel.data ?? undefined}
              aiEnabled={aiConfigured}
              openaiModel={openaiModel}
            />
          )
        ) : null}
      </div>

      {aiConfigured ? (
        <Accordion
          title="AI Summary"
          subtitle="Generated on demand — expand to run"
          badge={<TokenUsageBadge state={ai} />}
          onOpenChange={(open) => {
            if (open) void generateAiSummary();
          }}
        >
          <AiSummary state={ai} onRetry={() => void generateAiSummary()} />
        </Accordion>
      ) : (
        <Accordion title="AI Summary" subtitle="OpenAI not configured">
          <p className="hint">
            Set <code>OPENAI_API_KEY</code> in <code>.env</code> to enable the AI summary and
            AI-generated row actions.
          </p>
        </Accordion>
      )}

      <Accordion title="Run Usage" subtitle="Tokens and cost for this run's selected tables">
        <SessionUsagePanel
          schemaTimings={result.timings}
          tableTimings={tableTimings}
          columnTimings={columnTimings}
          sourceTable={`${result.source.schema}.${result.source.table}`}
          targetTable={`${result.target.schema}.${result.target.table}`}
        />
      </Accordion>

      <Accordion title="Raw JSON" subtitle="Debug payload">
        <pre className="raw-json">{JSON.stringify(raw, null, 2)}</pre>
      </Accordion>
    </section>
  );
}
