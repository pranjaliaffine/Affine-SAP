# SAP HANA Schema Validation Tool

A modular Python application that compares the **schema and table-level data** of
two SAP HANA tables and optionally uses the OpenAI API to generate a
professional, human-readable comparison report.

The tool detects missing/extra columns, data type, length, precision, scale,
nullability, default value and column-order differences, primary key mismatches,
and table-level metrics (row counts, duplicates, key/date ranges, checksum) —
then summarises everything with an AI-generated architect's report.

You can run it from the **CLI** or a minimal **web UI**.

---

## Features

- Reusable SAP HANA connectivity via the official `hdbcli` driver, with
  robust error handling (auth failure, network failure, invalid credentials,
  timeout, unexpected exceptions).
- Metadata extraction from `SYS.TABLE_COLUMNS`.
- Primary key extraction from the SAP HANA system catalog (`SYS.CONSTRAINTS`).
- Pure, unit-testable schema comparison producing a structured JSON report.
- Direct-SQL table-level validation (row counts, duplicates, deleted/inserted
  keys, date/key ranges, load timestamp, optional checksum).
- OpenAI integration (latest SDK) that turns the JSON into a concise report.
- Minimal React UI to enter table/validation options and view layered results.
- Clean console output, logging, type hints, docstrings, and no hardcoded
  secrets.

---

## Project Structure

```
table_validation/
├── backend/                    # Python backend (FastAPI + CLI)
│   ├── main.py                 # CLI entry point
│   ├── api.py                  # FastAPI web layer (all /api/* endpoints)
│   ├── validation_runner.py    # Shared validation orchestration (CLI + UI)
│   ├── hana_connection.py      # SAP HANA connectivity
│   ├── metadata.py             # Metadata + primary key extraction
│   ├── metadata_cache.py       # Short-TTL in-memory metadata cache
│   ├── schema_compare.py       # Schema comparison logic (Layer 1)
│   ├── validation/             # Layer 2/3 (table- and column-level) package
│   │   ├── table_level.py      # Layer 2 collectors/report
│   │   ├── column_level.py     # Layer 3 collectors/report (merged per-table query)
│   │   ├── metric_definitions.py  # Per-type metric catalog + SQL templates
│   │   ├── key_date_resolution.py # Key/date column resolution & suggestion
│   │   ├── compare_framework.py   # Generic compare/report-row builder
│   │   ├── sql_identifiers.py     # SQL-injection-safe identifier quoting
│   │   ├── reports.py             # CLI-facing Layer 2+3 combiner
│   │   └── errors.py
│   ├── llm_summary.py          # OpenAI integration (summary + row actions + cost)
│   ├── config.py                # Environment-based configuration
│   ├── timing.py                 # Per-step timing helper
│   ├── requirements.txt
│   ├── .env.example
│   └── .env                     # Local secrets — git-ignored, created by you
├── frontend/                    # React (Vite) UI
├── docs/                         # Generated pdoc HTML API reference (git-ignored)
├── .gitignore
└── README.md
```

---

## Installation

1. **Clone / copy** the project, then create and activate a virtual
   environment (from the `backend/` directory):

   ```bash
   cd backend
   python -m venv .venv
   # Windows (PowerShell)
   .venv\Scripts\Activate.ps1
   # macOS / Linux
   source .venv/bin/activate
   ```

2. **Install Python dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

3. **(UI only)** Install frontend dependencies:

   ```bash
   cd ../frontend
   npm install
   cd ..
   ```

---

## SAP HANA Configuration

You need a database user with read access to the target schemas and to the
`SYS` catalog views (`SYS.TABLE_COLUMNS`, `SYS.CONSTRAINTS`).

| Setting     | Description                                             |
| ----------- | ------------------------------------------------------- |
| Host        | HANA server hostname / IP                               |
| Port        | `30015` (on-premise, tenant DB) or `443` (HANA Cloud)   |
| User        | Database user                                           |
| Password    | Database password                                       |
| Encryption  | Required (`true`) for HANA Cloud                        |

---

## OpenAI Configuration

The LLM summary is generated via the standard **OpenAI API** using the
official SDK (`from openai import OpenAI`).

- Create or use an OpenAI project API key.
- Set `OPENAI_API_KEY` in your `.env`.
- Optionally set `OPENAI_MODEL` if you want a different model name.
- In the UI you can turn off “Run AI summary” and still view raw Layer 1 / Layer 2 results.

---

## Environment Variables

Copy `.env.example` to `.env` (inside `backend/`) and fill in real values:

```bash
cd backend
cp .env.example .env
```

| Variable                  | Required | Default | Description                          |
| ------------------------- | -------- | ------- | ------------------------------------ |
| `HANA_HOST`               | ✅       | —       | SAP HANA host                        |
| `HANA_PORT`               | ❌       | `30015` | SQL port                             |
| `HANA_USER`               | ✅       | —       | Database user                        |
| `HANA_PASSWORD`           | ✅       | —       | Database password                    |
| `HANA_ENCRYPT`            | ❌       | `true`  | Enable TLS                           |
| `HANA_SSL_VALIDATE_CERT`  | ❌       | `true`  | Validate server certificate          |
| `HANA_CONNECT_TIMEOUT_MS` | ❌       | `30000` | Connection timeout (ms)              |
| `OPENAI_API_KEY`          | ✅*      | —       | OpenAI project API key (*if AI on)   |
| `OPENAI_MODEL`            | ❌       | `gpt-5` | OpenAI model name                    |
| `VALIDATION_KEY_COLUMNS`  | ❌       | see config | Comma-separated business/PK columns |
| `VALIDATION_DATE_COLUMN`  | ❌       | see config | Min/max date column                |
| `VALIDATION_LOAD_TIMESTAMP_COLUMN` | ❌ | —    | Optional load/audit timestamp column |
| `VALIDATION_ENABLE_CHECKSUM` | ❌    | `false` | Enable row fingerprint               |
| `VALIDATION_CHECKSUM_MAX_ROWS` | ❌  | `500000`| Skip checksum above this row count |

> **Security:** `.env` is git-ignored. Never commit real credentials.
> Connection secrets stay in `.env`; the UI collects source/target tables and validation options at run time.

---

## Running the CLI

`main.py` still reads source/target table names from environment variables. If
you want to use the CLI, export or set:

- `SOURCE_SCHEMA`
- `SOURCE_TABLE`
- `TARGET_SCHEMA`
- `TARGET_TABLE`

```bash
cd backend
python main.py
```

Logs are written to **stderr**; the formatted report is written to
**stdout**, so you can redirect the report independently:

```bash
python main.py > report.txt
```

---

## Running the Web UI

Keep HANA (and optionally OpenAI) credentials in `.env`. Source / target table
selection now comes from the frontend only, so you do not need
`SOURCE_SCHEMA`, `SOURCE_TABLE`, `TARGET_SCHEMA`, or `TARGET_TABLE` in `.env`
for the web UI.

### Development (hot reload)

Terminal 1 — API (from `backend/`):

```bash
cd backend
uvicorn api:app --reload --port 8000
```

Terminal 2 — React (Vite proxies `/api` → port 8000; see `frontend/vite.config.ts`
if you change the API port):

```bash
cd frontend
npm run dev
```

Open **http://localhost:5173**.

### Production-style (single server)

```bash
cd frontend
npm run build
cd ../backend
uvicorn api:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000**. FastAPI serves `frontend/dist` when the build exists.

### What the UI shows

After a run:

1. **Overall** — source vs target, status chip, timestamp  
2. **Layer 1 – Schema Validation** — missing/extra columns, attribute diffs, PK  
3. **Layer 2 – Table-Level Validation** — metrics with source / target / delta / status  
4. **AI Summary** — Markdown report (if enabled)  
5. **Raw JSON** — optional debug accordion  

Config, connection, metadata, and table-validation errors appear as banners
without crashing the page.

---

## Sample Output

```
========== SOURCE TABLE ==========
Schema : SALES
Table  : CUSTOMER

========== TARGET TABLE ==========
Schema : SALES_QA
Table  : CUSTOMER

========== RAW COMPARISON ==========
{
  "column_order_difference": [],
  "datatype_difference": [
    {
      "column": "CUSTOMER_NAME",
      "source": "NVARCHAR",
      "target": "VARCHAR"
    }
  ],
  ...
}

========== AI SUMMARY ==========
- Schema Health: Moderate — core structure intact but with notable drift.
...
```

---

## Exit Codes

| Code | Meaning                          |
| ---- | -------------------------------- |
| `0`  | Success                          |
| `1`  | Unexpected fatal error           |
| `2`  | Configuration error              |
| `3`  | SAP HANA connection error        |
| `4`  | Metadata extraction error        |
| `5`  | Table-level validation error     |

---

## LLM Payload Shape & Token Cost Tracking

### How the JSON sent to the LLM is built to minimize tokens

`get_llm_summary()` (in `llm_summary.py`) never serializes the raw comparison
report it's given — it first passes it through `_compact_report()`, which
trims the payload down to only what the AI-summary prompt actually reads:

```
{
  "schema_comparison": { ... unchanged — already just diff lists ... },
  "table_level_validation": {
    "metrics_report_table": [ <non-passing rows only, capped at 40> ],
    "_summary": {"total_metrics": N, "failed_metrics": N, "omitted": N},
    "column_level_validation": {
      "report_rows": [ <non-passing rows only, capped at 60> ],
      "_summary": {
        "total_metrics": N, "failed_metrics": N, "omitted": N,
        "total_columns": N, "failed_columns": N
      }
    }
  }
}
```

Three things are stripped or filtered relative to what the UI itself
receives from `/api/validate/table` and `/api/validate/column`:

1. **`metric_definitions` is dropped entirely.** It's a static label/purpose/
   method dictionary for every possible metric (50+ entries across numeric,
   string, date, boolean) that gets attached to every response — the model
   never needs it because each row in `metrics_report_table`/`report_rows`
   already carries its own `purpose` text.
2. **The raw per-type `source`/`target`/`comparison` dicts are dropped.**
   They duplicate exactly what's already flattened into
   `metrics_report_table`/`report_rows` (metric, source, target, delta,
   match) — kept for the UI's own tables, useless for the LLM prompt.
3. **Passing rows (`match: true`) are filtered out**, capped, and replaced
   with a `_summary` block of counts. The system prompt only ever asks for
   the worst issues per layer, so passing rows are pure token cost with zero
   effect on the output — dropping them (while keeping a count, so the model
   can still say "0/45 columns mismatched") had no effect on the write-up
   quality, only on payload size. Layer identity is preserved by JSON
   nesting, not by row count — `schema_comparison`/`table_level_validation`/
   `column_level_validation` stay separate keys regardless of filtering.

On top of that, both the summary payload and the (separately, already-small)
per-row `get_row_actions()` payload use compact `json.dumps(..., separators=
(",", ":"))` instead of `indent=2` — whitespace in a pretty-printed JSON
payload is real tokens too.

Net effect measured on a representative sample report: **~87% smaller**
payload, with no loss of anything the prompt reads.

### How the token/cost figures update on their own

Two different UI surfaces call OpenAI, and both feed the same tracker:

- **AI Summary** (`/api/ai-summary`, one call per "Run" of the accordion).
- **Per-row layer actions** (`/api/layer-actions`) — fired every time a
  layer's mismatch rows are shown, or a different column is selected in
  Layer 3 — the most frequent caller by far.

Both endpoints return `token_usage` (prompt/completion/total tokens) and
`estimated_cost_usd`, computed server-side by `estimate_cost_usd()` in
`llm_summary.py` from a small `MODEL_PRICING_PER_1M` table (only models
whose pricing has been verified against OpenAI's own pricing page are
listed — an unlisted model yields `estimated_cost_usd: null` rather than a
guessed number).

On the frontend, every place that calls one of these two endpoints
(`useLayerActions.ts`, and `ReportView.tsx`'s `generateAiSummary`) calls
`recordLlmUsage(category, tokenUsage, cost, elapsedSeconds)` from
`frontend/src/lib/sessionUsage.ts` as soon as the response comes back.
That module holds a single, page-lifetime, module-level accumulator (not
React state, so it isn't tied to — or reset by — any one component
unmounting) keyed by category (`schema`/`table`/`column`/`ai_summary`), and
notifies subscribers via `useSyncExternalStore`. The **Session Usage**
accordion tab (`SessionUsagePanel.tsx`) subscribes to it via the
`useSessionUsage()` hook, so its table (time, AI calls, tokens, cost, per
layer) re-renders live the instant any LLM call anywhere in the app
resolves — no manual refresh, no prop threading needed to get the number
from wherever the call happened to wherever it's displayed.

---

## Notes

- All catalog queries are **parameterised** to avoid SQL injection.
- If the OpenAI call fails, the tool still returns the raw JSON comparison and
  degrades gracefully with an explanatory message.
- The database connection is always closed in a `finally` block.
- CLI and UI share `validation_runner.run_validation(...)`.
