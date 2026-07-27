# Data Migration Validation Platform

A modular application that compares **schema**, **table-level**, and **column-level**
metrics between two tables and optionally uses the OpenAI API for a human-readable
architect’s report and per-row remediation actions.

**Product UI:** Affine-branded web app titled **Data Migration Validation Platform**.  
**Runtime today:** validation executes against **SAP HANA ↔ SAP HANA** (official
`hdbcli` driver). The UI includes a multi-system “System connections” picker for
future connectors (Oracle, PostgreSQL, Snowflake, BW, local files, etc.); those
options are **preview-only** and are not sent to the backend.

You can run it from the **web UI** or the **CLI**.

---

## Features

- SAP HANA connectivity via `hdbcli`, with robust error handling (auth, network,
  timeout, unexpected failures).
- Metadata and primary-key extraction from the HANA catalog
  (`SYS.TABLE_COLUMNS`, `SYS.CONSTRAINTS`).
- **Layer 1 – Schema validation** — missing/extra columns; type, length,
  precision, scale, nullability, default, and column-order diffs; PK mismatch.
- **Layer 2 – Table-level validation** — row counts, duplicates, deleted/inserted
  keys, key/date ranges, load timestamp, optional checksum.
- **Layer 3 – Column-level validation** — per-column numeric / string / date /
  boolean profiling (merged per-table SQL).
- OpenAI integration — on-demand AI summary, per-row next actions, token/cost
  tracking in the UI.
- React (Vite) UI — searchable schema/table pickers, lazy layer load, session
  usage panel, timing breakdown.
- CLI and UI share core orchestration where applicable; secrets stay in `.env`
  (never hardcoded).

---

## Project Structure

```
table_validation/
├── backend/                         # Python (FastAPI + CLI)
│   ├── main.py                      # CLI entry point
│   ├── api.py                       # FastAPI — all /api/* endpoints
│   ├── validation_runner.py         # Shared orchestration + form defaults
│   ├── hana_connection.py           # SAP HANA connectivity
│   ├── metadata.py                  # Metadata + primary key extraction
│   ├── metadata_cache.py            # Short-TTL in-memory metadata cache
│   ├── schema_compare.py            # Layer 1 — table-pair schema comparison
│   ├── schema_level.py              # Schema-to-schema inventory + matched health
│   ├── validation/                  # Layers 2 & 3
│   │   ├── table_level.py           # Layer 2 collectors / report
│   │   ├── column_level.py          # Layer 3 collectors / report
│   │   ├── metric_definitions.py    # Metric catalog + SQL templates
│   │   ├── key_date_resolution.py   # Key/date column resolution
│   │   ├── compare_framework.py     # Generic compare / report rows
│   │   ├── sql_identifiers.py       # Safe identifier quoting
│   │   ├── reports.py               # CLI Layer 2+3 combiner
│   │   └── errors.py
│   ├── llm_summary.py               # OpenAI summary, row actions, cost
│   ├── config.py                    # Environment-based configuration
│   ├── timing.py                    # Per-step timing helper
│   ├── requirements.txt
│   ├── .env.example
│   └── .env                         # Local secrets — git-ignored
├── frontend/                        # React (Vite) UI
│   ├── public/
│   │   └── affine-logo.png          # Affine brand mark
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts               # Dev: port 5174 → API 8001
│   └── src/
│       ├── App.tsx                  # Shell, branding, run flow
│       ├── App.css
│       ├── api.ts
│       ├── types.ts
│       ├── components/              # Form, layers, AI, usage, …
│       └── lib/                     # sessionUsage, layer actions, …
├── docs/                            # Generated pdoc HTML (git-ignored)
├── .gitignore
└── README.md
```

---

## Installation

1. **Create and activate a virtual environment** (from `backend/`):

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

3. **Install frontend dependencies:**

   ```bash
   cd ../frontend
   npm install
   cd ..
   ```

4. **Configure environment:**

   ```bash
   cd backend
   cp .env.example .env
   # Edit .env with real HANA (and optional OpenAI) values
   ```

---

## SAP HANA Configuration

You need a database user with read access to the target schemas and to the
`SYS` catalog views (`SYS.TABLE_COLUMNS`, `SYS.CONSTRAINTS`).

| Setting    | Description                                           |
| ---------- | ----------------------------------------------------- |
| Host       | HANA server hostname / IP                             |
| Port       | `30015` (on-premise) or `443` (HANA Cloud)            |
| User       | Database user                                         |
| Password   | Database password                                     |
| Encryption | Required (`true`) for HANA Cloud                      |

Connection secrets live in `backend/.env`. The UI never receives passwords;
it only selects schemas/tables and validation options at run time.

---

## OpenAI Configuration

Optional. Used for the AI summary accordion and per-row layer actions.

- Set `OPENAI_API_KEY` in `.env`.
- Optionally set `OPENAI_MODEL` (default `gpt-5`).
- You can use the UI without AI; Layer 1–3 results still work.

---

## Environment Variables

| Variable                         | Required | Default   | Description                                      |
| -------------------------------- | -------- | --------- | ------------------------------------------------ |
| `HANA_HOST`                      | ✅       | —         | SAP HANA host                                    |
| `HANA_PORT`                      | ❌       | `30015`   | SQL port                                         |
| `HANA_USER`                      | ✅       | —         | Database user                                    |
| `HANA_PASSWORD`                  | ✅       | —         | Database password                                |
| `HANA_ENCRYPT`                   | ❌       | `true`    | Enable TLS                                       |
| `HANA_SSL_VALIDATE_CERT`         | ❌       | `true`    | Validate server certificate                      |
| `HANA_SSL_TRUST_STORE`           | ❌       | `certifi` | Trust store (`certifi` or a file path)           |
| `HANA_SSL_CRYPTO_PROVIDER`       | ❌       | —         | Optional crypto provider                         |
| `HANA_CONNECT_TIMEOUT_MS`        | ❌       | `30000`   | Connection timeout (ms)                          |
| `OPENAI_API_KEY`                 | ✅*      | —         | OpenAI API key (*if AI features used)            |
| `OPENAI_MODEL`                   | ❌       | `gpt-5`   | OpenAI model name                                |
| `SOURCE_SCHEMA` / `SOURCE_TABLE` | CLI      | —         | Source table (CLI only)                          |
| `TARGET_SCHEMA` / `TARGET_TABLE` | CLI      | —         | Target table (CLI only)                          |
| `VALIDATION_KEY_COLUMNS`         | ❌       | see config| Comma-separated business/PK columns              |
| `VALIDATION_DATE_COLUMN`         | ❌       | see config| Min/max date column                              |
| `VALIDATION_LOAD_TIMESTAMP_COLUMN` | ❌     | —         | Optional load/audit timestamp column             |
| `VALIDATION_ENABLE_CHECKSUM`     | ❌       | `false`   | Enable row fingerprint                           |
| `VALIDATION_CHECKSUM_MAX_ROWS`   | ❌       | `500000`  | Skip checksum above this row count               |
| `REPORT_OUTPUT_PATH`             | ❌       | —         | Optional CLI report output path                  |

> **Security:** `.env` is git-ignored. Never commit real credentials.

---

## Running the Web UI

### Development (hot reload)

Ports match `frontend/vite.config.ts` (Vite **5174**, API proxy → **8001**).

**Terminal 1 — API** (from `backend/`, venv activated):

```bash
cd backend
uvicorn api:app --reload --port 8001
```

**Terminal 2 — React:**

```bash
cd frontend
npm run dev
```

Open **http://localhost:5174/**. Vite proxies `/api` → `http://127.0.0.1:8001`.

### Production-style (single server)

```bash
cd frontend
npm run build
cd ../backend
uvicorn api:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000**. FastAPI serves `frontend/dist` when the build exists.

### What the UI shows

**Header**

- Affine logo (top left)
- Primary title: **Data Migration Validation Platform**
- Context line: updates from the system picker  
  (e.g. `SAP HANA Table Validation` or `SAP HANA ↔ Oracle Database Table Validation`)
- Tagline: compare schema and table-level metrics across databases

**System connections**

- Source / target system dropdowns (SAP HANA live; BW, Oracle, PostgreSQL,
  Snowflake, Local File are preview)
- Preview selections change labels only — execution remains HANA ↔ HANA

**After a run**

1. **Overall** — source vs target, status, timestamp, brief summary  
2. **Layer 1 – Schema** — loaded on Run (`POST /api/validate`)  
3. **Layer 2 – Table** — fetched when the layer is selected  
4. **Layer 3 – Column** — fetched when the layer is selected  
5. **AI Summary** — on-demand Markdown report (if OpenAI configured)  
6. **Session usage** — tokens, estimated cost, timing  
7. **Raw JSON** — optional debug accordion  

Config, connection, and validation errors appear as banners without crashing
the page.

---

## API Endpoints

| Method | Path                        | Purpose                                      |
| ------ | --------------------------- | -------------------------------------------- |
| GET    | `/api/health`               | Liveness                                     |
| GET    | `/api/defaults`             | Non-secret form defaults + config flags      |
| GET    | `/api/schemas`              | List schemas                                 |
| GET    | `/api/tables?schema=`       | List tables in a schema                      |
| GET    | `/api/column-suggestions`   | Suggest key/date columns from both tables    |
| POST   | `/api/validate`             | Layer 1 (table-pair schema) + run setup      |
| POST   | `/api/validate/schemas`     | Schema-to-schema inventory + matched health  |
| POST   | `/api/validate/table`       | Layer 2 (table-level) on demand              |
| POST   | `/api/validate/column`      | Layer 3 (column-level) on demand             |
| POST   | `/api/layer-actions`        | Per-row AI remediation actions               |
| POST   | `/api/ai-summary`           | On-demand AI summary from computed results   |

---

## Validation Layers

| Layer / Mode | When | What it checks |
| ------------ | ---- | -------------- |
| **Schema comparison** | Mode: Schema comparison | Whole-schema inventory: tables only in source/target; for matching names, column + PK health (pass/fail with difference counts). Drill into a table via **Open table validation**. |
| **1 Schema (table pair)** | On Run (table mode) | Catalog-only for one table pair: missing/extra columns; datatype, length, precision, scale, nullable, default, order; primary key |
| **2 Table** | When layer selected | Direct SQL: `row_count`, duplicates, deleted/inserted keys, min/max date & key, load timestamp, optional `checksum_sha256` |
| **3 Column** | When layer selected | Per-column profiling (numeric / string / date / boolean). Optional expensive string char-class metrics via UI flag |

### Schema comparison API

| Method | Path | Purpose |
| ------ | ---- | ------- |
| POST | `/api/validate/schemas` | Body: `{ source_schema, target_schema }`. Returns inventory + matched-table schema status. |

---

## Running the CLI

CLI reads source/target table names from environment variables:

- `SOURCE_SCHEMA`, `SOURCE_TABLE`
- `TARGET_SCHEMA`, `TARGET_TABLE`

```bash
cd backend
python main.py
```

Logs go to **stderr**; the formatted report goes to **stdout**:

```bash
python main.py > report.txt
```

Optional `REPORT_OUTPUT_PATH` writes Markdown/HTML report files.

### Exit codes

| Code | Meaning                      |
| ---- | ---------------------------- |
| `0`  | Success                      |
| `1`  | Unexpected fatal error       |
| `2`  | Configuration error          |
| `3`  | SAP HANA connection error    |
| `4`  | Metadata extraction error    |
| `5`  | Table-level validation error |

---

## Sample Output (CLI)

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

## LLM Payload Shape & Token Cost Tracking

### Compact JSON sent to the model

`get_llm_summary()` (in `llm_summary.py`) never serializes the full raw report.
It first runs `_compact_report()`, which keeps only what the summary prompt needs:

- Schema diffs unchanged (already compact)
- Table / column report rows: **non-passing only**, capped
- `_summary` counts so the model can still state “0/N mismatched”
- Static `metric_definitions` and duplicate raw source/target dicts dropped
- Compact `json.dumps(..., separators=(",", ":"))` (no pretty-print whitespace)

Typical effect on a representative report: **~87% smaller** payload with no loss
of what the prompt reads.

### Token / cost tracking in the UI

Two surfaces call OpenAI and both update the same session tracker:

- **AI Summary** — `/api/ai-summary`
- **Per-row layer actions** — `/api/layer-actions`

Each response includes `token_usage` and `estimated_cost_usd` (from
`MODEL_PRICING_PER_1M` when the model is known). The frontend
`sessionUsage` module accumulates by category (`schema` / `table` / `column` /
`ai_summary`) and the **Session Usage** panel updates live.

---

## Notes

- Catalog and validation SQL use safe parameterisation / identifier quoting.
- If OpenAI fails, raw comparison results still return; AI degrades gracefully.
- Database connections are closed in `finally` blocks.
- Cross-database connectors in the UI are **preview only**; live validation is
  SAP HANA ↔ SAP HANA until additional drivers are implemented.
- Frontend scripts: `npm run dev` | `npm run build` | `npm run preview`.
