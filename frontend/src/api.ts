import type {
  AiSummaryResponse,
  ApiErrorDetail,
  ColumnLevelResponse,
  ColumnSuggestions,
  FormDefaults,
  LayerActionsResponse,
  SchemaComparison,
  SchemaInventoryResult,
  TableLevelResponse,
  TableLevelValidation,
  ValidatePayload,
  ValidationResult,
} from "./types";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

async function parseError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { detail?: ApiErrorDetail | string };
    if (typeof body.detail === "string") {
      return new ApiError(body.detail, "error", res.status);
    }
    if (body.detail && typeof body.detail === "object") {
      return new ApiError(
        body.detail.message || "Request failed",
        body.detail.code || "error",
        res.status,
      );
    }
  } catch {
    // fall through
  }
  return new ApiError(res.statusText || "Request failed", "error", res.status);
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await parseError(res);
  return res.json() as Promise<T>;
}

export async function fetchDefaults(): Promise<FormDefaults> {
  const res = await fetch("/api/defaults");
  if (!res.ok) throw await parseError(res);
  return res.json() as Promise<FormDefaults>;
}

export async function fetchSchemas(): Promise<string[]> {
  const res = await fetch("/api/schemas");
  if (!res.ok) throw await parseError(res);
  const body = (await res.json()) as { schemas: string[] };
  return body.schemas ?? [];
}

export async function fetchTables(schema: string): Promise<string[]> {
  const q = encodeURIComponent(schema.trim());
  const res = await fetch(`/api/tables?schema=${q}`);
  if (!res.ok) throw await parseError(res);
  const body = (await res.json()) as { tables: string[] };
  return body.tables ?? [];
}

export async function fetchColumnSuggestions(
  sourceSchema: string,
  sourceTable: string,
  targetSchema: string,
  targetTable: string,
): Promise<ColumnSuggestions> {
  const params = new URLSearchParams({
    source_schema: sourceSchema.trim(),
    source_table: sourceTable.trim(),
    target_schema: targetSchema.trim(),
    target_table: targetTable.trim(),
  });
  const res = await fetch(`/api/column-suggestions?${params.toString()}`);
  if (!res.ok) throw await parseError(res);
  return res.json() as Promise<ColumnSuggestions>;
}

/** Layer 1 (schema) + run setup. Layers 2/3 are separate on-demand calls below. */
export async function runValidation(payload: ValidatePayload): Promise<ValidationResult> {
  return postJson("/api/validate", {
    source_schema: payload.source_schema,
    source_table: payload.source_table,
    target_schema: payload.target_schema,
    target_table: payload.target_table,
  });
}

/** Whole-schema inventory + matched-table schema health. */
export async function runSchemaInventory(
  sourceSchema: string,
  targetSchema: string,
): Promise<SchemaInventoryResult> {
  return postJson("/api/validate/schemas", {
    source_schema: sourceSchema.trim(),
    target_schema: targetSchema.trim(),
  });
}

/** Layer 2 only — called when the user selects "Table-Level" in the layer picker. */
export async function fetchTableLevel(payload: ValidatePayload): Promise<TableLevelResponse> {
  return postJson("/api/validate/table", {
    source_schema: payload.source_schema,
    source_table: payload.source_table,
    target_schema: payload.target_schema,
    target_table: payload.target_table,
    key_columns: payload.key_columns,
    date_column: payload.date_column,
    load_timestamp_column: payload.load_timestamp_column,
    enable_checksum: payload.enable_checksum,
    checksum_max_rows: payload.checksum_max_rows,
  });
}

/** Layer 3 only — called when the user selects "Column-Level" in the layer picker. */
export async function fetchColumnLevel(payload: ValidatePayload): Promise<ColumnLevelResponse> {
  return postJson("/api/validate/column", {
    source_schema: payload.source_schema,
    source_table: payload.source_table,
    target_schema: payload.target_schema,
    target_table: payload.target_table,
    include_string_char_metrics: payload.include_string_char_metrics,
  });
}

export async function fetchAiSummary(
  schemaComparison: SchemaComparison,
  tableLevelValidation: TableLevelValidation,
  openaiModel: string,
): Promise<AiSummaryResponse> {
  return postJson("/api/ai-summary", {
    schema_comparison: schemaComparison,
    table_level_validation: tableLevelValidation,
    openai_model: openaiModel.trim() || null,
  });
}

/** Per-row remediation actions for whichever rows a layer is currently showing. */
export async function fetchLayerActions(
  layer: string,
  rows: Array<Record<string, unknown>>,
  openaiModel: string,
): Promise<LayerActionsResponse> {
  return postJson("/api/layer-actions", {
    layer,
    rows,
    openai_model: openaiModel.trim() || null,
  });
}
