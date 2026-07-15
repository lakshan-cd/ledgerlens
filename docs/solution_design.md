# Solution Design — LedgerLens (Account Statement Analyzer)

_Trafforge AI Workforce Hackathon · Team LedgerLens_

## What the system does

LedgerLens is a web application where a personal-banking customer uploads a bank or credit-card
statement (PDF or CSV, any bank's layout) and receives: categorised transactions, monthly
income/expense/savings analysis, a cash-flow view, recurring-payment and anomaly detection,
seven "watchlist" analyses (duplicates, hidden fees, failed transactions, salary consistency,
cash-heavy behaviour, loan affordability, saving suggestions), a verified plain-English summary,
and an **ask-your-statement chatbot**. It is a working product, not a mockup: judges upload real
statements live.

## Governing pattern: deterministic-compute + LLM-narration

The single most important design decision, borrowed from production fintech copilots:
**Claude reads and narrates; pandas computes.** The LLM converts arbitrary documents into a
canonical transaction table and writes prose — but every number displayed, summarised, or spoken
by the chatbot is computed deterministically (integer cents, `Decimal` parsing, never floats).
A hallucinated figure is structurally unable to reach the screen.

## Data flow: upload → insight

```
Upload (PDF/CSV, ≤20MB, in-memory only)
  └─ encrypted-PDF gate (pypdf) → password prompt if locked, in-memory decrypt
PDF path                                     CSV path
  pdfplumber pre-pass (row density, text)      charset detect + delimiter sniff
  chunked native-PDF extraction by Claude      ONE Claude call maps columns → ColumnMap
  (8-page windows, 1-page overlap, parallel    (date/debit/credit/amount/balance cols,
   behind Semaphore(3); stop_reason==           date format, separators, sign convention)
   max_tokens → split & re-extract;            pandas parses ALL rows deterministically
   page-tagged rows → exact overlap dedupe)     from that map — Claude never touches bulk rows
  └───────────────┬───────────────────────────────┘
        Normalization: integer cents, ISO dates (DD/MM vs MM/DD resolved by
        monotonicity), merchant keys, PII MASKING at this single choke point
        Validation (advisory): opening + Σcredits − Σdebits == closing (to the cent,
        with automatic sign-flip self-heal), per-row running-balance continuity
        (mismatches pinpointed to the row), date checks → Data-Quality badge
        Categorisation: ~70 ordered regex rules (60-75% of rows, instant, explainable)
        → unresolved merchants deduped → ONE Claude structured-output call → cache
        → deterministic sign-consistency guard (debit ≠ Income, credit ≠ Cash Withdrawals)
        Insights engine (pure pandas): monthly income/expenses/savings rate, top
        categories, largest transactions, recurring detection (cadence bands),
        spike detection (IQR / MAD by month count), cash-flow view + continuity
        7 bonus detectors (flags.py) → alerts
        └─ NL summary: facts JSON → Claude prose → numeric VERIFIER (every numeral
           must exist in the facts) → regenerate once → template fallback
        └─ Chatbot: Claude tool-use loop over search_transactions / aggregate /
           get_insights — tool results carry server-computed counts+totals
```

Progress streams to the browser over SSE while the pipeline runs; heavy work runs in threads
(`anyio.to_thread`) so the event stream and chat stay responsive.

## AI models/APIs used, and why

| Use | Model / API feature | Why |
|---|---|---|
| PDF extraction | Claude `claude-opus-4-8`, native PDF input (base64 document blocks) + **structured outputs** (`output_config` json_schema) | Only approach that survives arbitrary/scanned bank layouts judges may upload; schema-constrained output means no JSON parsing failures |
| CSV column mapping | Same, one small structured-output call | LLM-as-schema-mapper: the model maps headers once; pandas parses every row deterministically |
| Categorisation (tier 2) | Same, one structured-output call per statement, enum-constrained to the 11 categories, **masked** descriptions only | Handles the long tail rules can't; merchant-level dedupe keeps it to one cheap call |
| NL summary + saving suggestions | Same, plain generation, verified | Grounded generation: prose quality from the model, numbers from pandas |
| Chatbot | Same, **tool use** (function calling) with prompt caching on the per-session system context | The standard anti-hallucination pattern for live Q&A over structured data |

A `FALLBACK_MODEL` environment switch (default `claude-sonnet-4-6`) covers primary-model latency
spikes or outages during the demo. No sampling parameters are sent (removed on opus-4-8); no
assistant prefills (unsupported) — structured outputs do all format forcing.

## Components

- **Backend** — Python FastAPI (async, single container): `parsers` / `normalize` / `validate` /
  `rules` / `categorize` / `insights` / `flags` / `summary` / `chat` / `pii` / `store`; all Claude
  access isolated in `llm.py`. Sessions are RAM-only with a 60-minute TTL (privacy by default).
- **Frontend** — React (Vite + TypeScript + Tailwind + Recharts) SPA served by the same FastAPI
  process: upload → live processing view → dashboard (KPIs, quality badge, verified summary,
  cash-flow chart, category donut, recurring, watchlist, affordability sliders, transactions
  table with explainable category chips and inline recategorise) → chat drawer with sources.
- **QA** — 89 pytest tests (mocked LLM; deterministic and free in CI) over synthetic fixtures with
  planted patterns; measured categorisation accuracy on a 200-row labelled fixture; live-API smoke
  mode behind `RUN_LIVE_LLM=1`.
- **CI/CD** — GitHub Actions: ruff → pytest (+ auto-rendered Test Cases doc artifact) → Docker
  build + container health smoke → Render deploy hook (Render auto-deploy is OFF: the pipeline is
  the only deployment path). Secrets live only in Render env vars / GitHub Secrets.

## Key trade-offs

- **No database in the default path** — in-memory sessions are faster to build, stronger for
  privacy ("nothing is stored"), and remove a failure mode on stage. Opt-in persistence writes
  masked JSON only, Fernet-encrypted, to SQLite.
- **LLM-first PDF extraction** (not parser-first) — deterministic PDF parsers win on speed for
  known layouts but fail unpredictably on unknown ones; the demo format makes unknown layouts
  the primary case. pdfplumber is retained as an advisory cross-check and text-fallback feeder.
- **Advisory validation** — a statement without balances degrades to an honest "not verifiable"
  badge rather than a false failure.
