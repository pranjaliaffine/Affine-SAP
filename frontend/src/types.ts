export type OverallStatus = "pass" | "warn" | "fail";

export interface FormDefaults {
  source_schema: string;
  source_table: string;
  target_schema: string;
  target_table: string;
  key_columns: string;
  date_column: string;
  load_timestamp_column: string;
  enable_checksum: boolean;
  checksum_max_rows: number;
  openai_model: string;
  run_ai_summary: boolean;
  hana_configured: boolean;
  openai_configured: boolean;
}

export interface ValidatePayload {
  source_schema: string;
  source_table: string;
  target_schema: string;
  target_table: string;
  key_columns: string;
  // Comma-separated — one or more source-table date columns (multi-select).
  date_column: string;
  load_timestamp_column: string;
  enable_checksum: boolean;
  checksum_max_rows: number;
  // Layer 3 only — the 6 LIKE_REGEXPR string character-class metrics are the
  // dominant cost of that query on wide/large tables (measured 30-90s+ vs
  // <1s for everything else); off by default, opt-in via a checkbox.
  include_string_char_metrics: boolean;
  // Not sent to /api/validate (which never runs the LLM) — carried on the
  // form so it's available when the AI Summary section is opened and
  // /api/ai-summary is called on demand.
  openai_model: string;
}

export interface DiffEntry {
  column: string;
  source?: unknown;
  target?: unknown;
}

export interface SchemaComparison {
  missing_columns: string[];
  extra_columns: string[];
  datatype_difference: DiffEntry[];
  length_difference: DiffEntry[];
  precision_difference: DiffEntry[];
  scale_difference: DiffEntry[];
  nullable_difference: DiffEntry[];
  default_difference: DiffEntry[];
  column_order_difference: DiffEntry[];
  primary_key_difference: boolean;
}

export interface MetricRow {
  metric: string;
  metric_key: string;
  purpose: string;
  sql_method?: string;
  source: unknown;
  target: unknown;
  delta: unknown;
  match: boolean | null;
  note?: string | null;
}

export interface ColumnMetricRow {
  column: string;
  column_type?: "numeric" | "string" | "date" | "boolean";
  metric: string | null;
  metric_key: string | null;
  purpose?: string | null;
  source: unknown;
  target: unknown;
  delta: unknown;
  match: boolean | null;
  note?: string | null;
}

export interface ColumnLevelValidation {
  metric_definitions: Record<string, { label: string; purpose: string; method: string }>;
  source: Record<string, unknown>;
  target: Record<string, unknown>;
  comparison: Record<string, unknown>;
  report_rows: ColumnMetricRow[];
}

export interface TableLevelValidation {
  data_source?: string;
  metrics_report_table: MetricRow[];
  source: Record<string, unknown>;
  target: Record<string, unknown>;
  comparison: Record<string, unknown>;
}

export interface TableSide {
  schema: string;
  table: string;
  primary_keys?: string[];
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export type Timings = Record<string, number>;

/** Response from /api/validate — Layer 1 (schema) + run setup only. Layers 2
 * and 3 are fetched separately, on demand, once the user selects them. */
export interface ValidationResult {
  schema_comparison: SchemaComparison;
  source: TableSide;
  target: TableSide;
  run_timestamp: string;
  timings?: Timings;
}

export interface TableLevelResponse {
  table_level_validation: TableLevelValidation;
  timings?: Timings;
}

export interface ColumnLevelResponse {
  column_level_validation: ColumnLevelValidation;
  timings?: Timings;
}

export interface ColumnSuggestionColumn {
  name: string;
  datatype: string | null;
  is_source_primary_key: boolean;
  is_target_primary_key: boolean;
  is_key_eligible: boolean;
  is_nullable: boolean;
}

export interface ColumnSuggestions {
  columns: ColumnSuggestionColumn[];
  suggested_key_columns: string[];
  suggested_date_column: string | null;
  // Date-typed columns from the SOURCE table only — no target cross-check.
  source_date_columns: string[];
  key_type_eligible_columns: string[];
  key_eligible_columns: string[];
  timings?: Record<string, number>;
}

export interface AiSummaryResponse {
  ai_summary: string;
  token_usage: TokenUsage | null;
  // null when the configured model isn't in the backend's verified pricing table.
  estimated_cost_usd: number | null;
}

export type ActionSeverity = "Critical" | "High" | "Medium" | "Low";

export interface LayerAction {
  id: string;
  severity: ActionSeverity;
  action: string;
}

export interface LayerActionsResponse {
  layer: string;
  actions: LayerAction[];
  token_usage: TokenUsage | null;
  estimated_cost_usd: number | null;
}

export interface ApiErrorDetail {
  code?: string;
  message?: string;
}

/** Whole-schema inventory comparison (POST /api/validate/schemas). */
export interface SchemaDifferenceSummary {
  missing_columns: number;
  extra_columns: number;
  datatype_difference: number;
  length_difference: number;
  precision_difference: number;
  scale_difference: number;
  nullable_difference: number;
  default_difference: number;
  column_order_difference: number;
  primary_key_difference: boolean;
}

export interface SchemaPresenceRow {
  table: string;
  column_count: number;
  row_count: number | null;
}

export interface MatchedTableRow {
  table: string;
  status: "pass" | "fail";
  source_column_count: number;
  target_column_count: number;
  source_row_count: number | null;
  target_row_count: number | null;
  source_primary_keys: string[];
  target_primary_keys: string[];
  difference_count: number;
  difference_summary: SchemaDifferenceSummary;
}

export interface SchemaInventorySummary {
  source_table_count: number;
  target_table_count: number;
  only_in_source_count: number;
  only_in_target_count: number;
  matched_count: number;
  matched_pass_count: number;
  matched_fail_count: number;
  overall_status: OverallStatus;
}

export interface SchemaInventoryResult {
  source_schema: string;
  target_schema: string;
  summary: SchemaInventorySummary;
  only_in_source: SchemaPresenceRow[];
  only_in_target: SchemaPresenceRow[];
  matched_tables: MatchedTableRow[];
  run_timestamp: string;
  timings?: Timings;
}

export type CompareMode = "table" | "schema";

