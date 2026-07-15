# LedgerLens — Account Statement Analyzer

Clarity for your money. Upload a bank or credit-card statement (PDF or CSV, any bank), get
categorised transactions, cash-flow analysis, a verified plain-English summary, seven watchlist
analyses, and an ask-your-statement chatbot — with privacy as a visible product feature.

Built for the Trafforge AI Workforce Hackathon. **Working product, not a mockup.**

## Architecture in one line

**Deterministic-compute + LLM-narration:** Claude (`claude-opus-4-8`) reads arbitrary statement
layouts (native PDF vision + structured outputs) and narrates; pandas computes every number that
reaches the screen (integer cents, balance reconciliation to the cent, verified summary, tool-
grounded chat). See [docs/solution_design.md](docs/solution_design.md).

## Run locally

```bash
# Backend (Python 3.12+)
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r backend/requirements-dev.txt
export ANTHROPIC_API_KEY=sk-ant-...                  # Windows: $env:ANTHROPIC_API_KEY="..."
cd backend && uvicorn app.main:app --reload          # http://localhost:8000

# Frontend (Node 20+), separate terminal
cd frontend && npm install && npm run dev            # http://localhost:5173 (proxies /api)
```

Sample statements (synthetic, incl. an encrypted PDF — password `demo1234`):
`python scripts/generate_fixtures.py` → `backend/tests/fixtures/`.

## Tests & lint

```bash
python -m pytest backend/tests -q        # 89 tests, LLM mocked (offline, free)
RUN_LIVE_LLM=1 python -m pytest ...      # same suite against the real Claude API
ruff check backend
python scripts/render_test_cases.py      # regenerates docs/test_cases.md from recorded results
```

## Docker

```bash
docker build -t ledgerlens .
docker run -p 8000:8000 -e ANTHROPIC_API_KEY=sk-ant-... ledgerlens
```

## Deploy (Render + GitHub Actions, ~5 minutes)

1. Push this repo to GitHub.
2. Render → **New → Blueprint** → select the repo ([render.yaml](render.yaml) configures the
   service). Set `ANTHROPIC_API_KEY` in the service's Environment tab.
3. Turn **Auto-Deploy OFF** (Settings → Build & Deploy) and copy the **Deploy Hook URL**.
4. GitHub repo → Settings → Secrets → Actions → add `RENDER_DEPLOY_HOOK`.
5. Push to `main`: the pipeline runs lint → tests → Docker smoke → deploy hook. The pipeline is
   the only deployment path.

## Configuration (env vars)

| Var | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | _(none — required)_ | Claude API key; set in env / Render |
| `ANTHROPIC_MODEL` | `claude-opus-4-8` | primary model |
| `FALLBACK_MODEL` | (unset) | retry model on API failure (demo resilience) |
| `FERNET_KEY` | (unset) | enables opt-in encrypted persistence |
| `SESSION_TTL_SECONDS` | `3600` | ephemeral session lifetime |

## Documentation deliverables

[Solution Design](docs/solution_design.md) · [Data Dictionary](docs/data_dictionary.md) ·
[Test Cases](docs/test_cases.md) (rendered from live pytest results) ·
[AI Usage Log](docs/ai_usage_log.md) · [Privacy & Security Notes](docs/privacy_security_notes.md) ·
[Demo Script](docs/demo_script.md)
