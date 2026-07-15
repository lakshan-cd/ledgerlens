"""Run the full app with DETERMINISTIC MOCK LLM functions (no API key needed).

For offline demos and frontend E2E verification only — extraction/categorisation/
summary/chat behave exactly like the test suite's fakes. The real product path
(with ANTHROPIC_API_KEY set) uses `uvicorn app.main:app` as usual.

Run from repo root:  python scripts/dev_server_mock.py  [port]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app import llm  # noqa: E402
from tests.conftest import FakeChatStream, _canned_statement_extract, _column_map_for  # noqa: E402


def apply_mocks() -> None:
    canned = _canned_statement_extract()

    async def fake_extract_pdf_chunk(pdf_bytes, *, context_note=""):
        return canned

    async def fake_extract_text_chunk(text, *, context_note=""):
        return canned

    async def fake_map_csv_columns(sample):
        return _column_map_for(sample)

    async def fake_classify_merchants(merchants):
        return [
            {"merchant_key": m["merchant_key"], "category": "Others", "confidence": 0.4,
             "reason": "no strong signal (mock mode)"}
            for m in merchants
        ]

    async def fake_narrate_summary(facts_json):
        import json

        facts, _ = json.JSONDecoder().raw_decode(facts_json)
        parts = [f"You made {facts['transaction_count']} transactions between {facts['period']}."]
        if "total_income" in facts:
            parts.append(f"You received {facts['total_income']} in income and spent {facts['total_expenses']}.")
        else:
            parts.append(f"You spent {facts['total_expenses']}.")
        if "top_spending_category" in facts:
            parts.append(f"Your biggest category was {facts['top_spending_category']} at {facts['top_category_amount']}.")
        return " ".join(parts)

    async def fake_narrate_suggestions(levers_json):
        import json

        levers = json.loads(levers_json)
        subs = levers.get("subscriptions_monthly_cents", 0) / 100
        return json.dumps([f"Cancelling unused subscriptions could save {subs:.2f} per month."])

    llm.extract_pdf_chunk = fake_extract_pdf_chunk
    llm.extract_text_chunk = fake_extract_text_chunk
    llm.map_csv_columns = fake_map_csv_columns
    llm.classify_merchants = fake_classify_merchants
    llm.narrate_summary = fake_narrate_summary
    llm.narrate_suggestions = fake_narrate_suggestions
    llm.chat_stream = lambda **kw: FakeChatStream(**kw)
    print(">>> MOCK MODE: all LLM calls are deterministic fakes (no API key used) <<<")


if __name__ == "__main__":
    import uvicorn

    apply_mocks()
    from app.main import app

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    uvicorn.run(app, host="127.0.0.1", port=port)
