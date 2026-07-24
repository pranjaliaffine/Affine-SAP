/** Markdown table shape shared by SummaryTable and SchemaLayer's fallback table. */
export interface MarkdownTable {
  headers: string[];
  rows: string[][];
  /** Original pipe-table markdown fragment. */
  markdown: string;
}
