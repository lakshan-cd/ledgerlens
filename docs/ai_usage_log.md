# AI Usage Log — LedgerLens

_Contemporaneous record of how AI tools were used during the build, per the hackathon
documentation requirements. Two distinct uses: (A) AI **embedded in the product**, and
(B) AI **as build tooling**._

## A. AI embedded in the product (runtime)

| # | Where | Tool / API | Purpose & prompt shape | Output used as-is or modified? |
|---|---|---|---|---|
| A1 | `backend/app/llm.py::extract_pdf_chunk` | Anthropic Claude API (`claude-opus-4-8`), native PDF input + structured outputs | Convert an arbitrary statement PDF chunk into a schema-constrained transaction table ("extract EVERY transaction row exactly as printed… never compute values") | Modified: output is normalized (integer cents, date disambiguation), validated against the statement's own balances, sign-flip self-healed, and PII-masked before any use |
| A2 | `llm.py::map_csv_columns` | Claude, structured outputs | Map an unknown CSV's header + 8 masked sample rows onto the canonical schema (columns, date format, separators, sign convention) | Modified: the map is applied deterministically by pandas; >10% row-parse failures trigger a repair retry |
| A3 | `llm.py::classify_merchants` | Claude, structured outputs (enum-constrained) | Categorise merchants the rule tier couldn't, deduped by merchant key, masked text only | Modified: post-processed by a deterministic sign-consistency guard; user can override in the UI |
| A4 | `llm.py::narrate_summary` / `narrate_suggestions` | Claude | Write the plain-English summary / saving suggestions **using only server-computed facts** | Verified: a deterministic verifier rejects any numeral not present in the computed facts; one regeneration, then a template fallback |
| A5 | `llm.py::chat_stream` + `chat.py` | Claude, tool use (function calling), prompt caching, streaming | Ask-your-statement chatbot; tools `search_transactions`/`aggregate`/`get_insights` return server-computed counts and totals | Grounded: every figure comes from a tool result; "not in your statement data" when absent |

## B. AI as build tooling (development)

| # | Step | Tool | Purpose | Output used as-is or modified? |
|---|---|---|---|---|
| B1 | Requirements analysis | Claude (Claude Code) | Parsed the hackathon brief into a requirement/rubric map; identified the live-demo risks | Reviewed by team |
| B2 | Architecture | Claude multi-agent "judge panel": 3 independent architecture proposals (demo-risk, accuracy, product/UX lenses) scored by 3 judge agents against the official 100-pt rubric, then synthesized | Chose the deterministic-compute + LLM-narration architecture; surfaced blind spots none of the single designs had (password-protected PDFs, credit-card semantics, output-token truncation, event-loop blocking) | Modified: final architecture hand-reviewed; several panel suggestions replaced (e.g. key-based overlap dedupe → page-tagged dedupe) |
| B3 | Backend implementation | Claude Code | Generated `parsers/normalize/validate/rules/categorize/insights/flags/summary/chat/pii/store/main` per the approved design | Modified: iterated against the test suite; 3 bugs found & fixed by tests (rule-order METRO collision, merchant-key residue, 8-digit account mask gap) |
| B4 | Test suite + fixtures | Claude Code | 89 pytest tests, synthetic statement generator (6 fixture files incl. encrypted + garbage PDFs), `record_case` instrumentation | Test expectations hand-checked against independently computed ground truth |
| B5 | Frontend | Claude Code (parallel agent) | React/TS/Tailwind/Recharts SPA against the fixed API contract | Verified by `npm run build` + `tsc --noEmit` + manual E2E pass |
| B6 | Docs | Claude Code | This documentation set; Test Cases doc **rendered from recorded pytest results**, not written by hand | Reviewed for accuracy against the code |
| B7 | CI/CD | Claude Code | GitHub Actions workflow, multi-stage Dockerfile, Render blueprint | Verified by pipeline run |

_Note: every LLM call in the product goes through `backend/app/llm.py`; the test suite replaces
that module with deterministic fakes, so CI proves the product logic without AI variance, while
`RUN_LIVE_LLM=1` re-runs the same suite against the real API._
