"""Test infrastructure.

- FakeAnthropic: monkeypatches every function in app.llm so the whole pipeline
  runs deterministically, offline, and free in CI. Set RUN_LIVE_LLM=1 to run
  against the real Claude API instead (requires ANTHROPIC_API_KEY).
- record_case: deliberate instrumentation for the hackathon Test Cases doc —
  each call appends {test_id, feature, input, expected, actual, passed} to
  reports/test_cases.jsonl, later rendered to docs/test_cases.md.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
REPORTS = Path(__file__).parent / "reports"
LIVE = os.environ.get("RUN_LIVE_LLM") == "1"


@pytest.fixture(scope="session")
def ground_truth() -> dict:
    return json.loads((FIXTURES / "ground_truth.json").read_text())


# ---------------------------------------------------------------------------
# record_case -> docs/test_cases.md
# ---------------------------------------------------------------------------

_CASES_FILE = REPORTS / "test_cases.jsonl"


def pytest_sessionstart(session):
    REPORTS.mkdir(exist_ok=True)
    _CASES_FILE.write_text("")


@pytest.fixture
def record_case(request):
    def _record(test_id: str, feature: str, input_desc: str, expected: str, actual: str, passed: bool = True):
        with open(_CASES_FILE, "a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    {
                        "test_id": test_id,
                        "feature": feature,
                        "test_function": request.node.nodeid.split("::")[-1],
                        "input": input_desc,
                        "expected": expected,
                        "actual": actual,
                        "passed": passed,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    return _record


# ---------------------------------------------------------------------------
# FakeAnthropic
# ---------------------------------------------------------------------------


def _canned_statement_extract() -> dict:
    """StatementExtract built from the clean CSV fixture — what a perfect
    native-PDF extraction of statement_bank_c.pdf would return."""
    gt = json.loads((FIXTURES / "ground_truth.json").read_text())
    txns = []
    with open(FIXTURES / "clean_bank_a.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    per_page = (len(rows) + 2) // 3
    for i, r in enumerate(rows):
        txns.append(
            {
                "page": min(3, i // per_page + 1),
                "date": r["Date"],
                "description": r["Description"],
                "debit": float(r["Debit"]) if r["Debit"] else None,
                "credit": float(r["Credit"]) if r["Credit"] else None,
                "balance": float(r["Balance"]) if r["Balance"] else None,
                "reference": r["Reference"] or None,
            }
        )
    return {
        "statement_type": "bank_account",
        "bank_name": "First Meridian Bank",
        "account_holder": "Alex Morgan",
        "account_number": "0044 6299 1755",
        "currency": "AUD",
        "period_start": "2026-03-01",
        "period_end": "2026-05-31",
        "opening_balance": gt["opening_cents"] / 100,
        "closing_balance": gt["closing_cents"] / 100,
        "transactions": txns,
    }


def _column_map_for(sample: str) -> dict:
    base = {
        "header_row_index": 0,
        "debit_col": None,
        "credit_col": None,
        "amount_col": None,
        "balance_col": None,
        "reference_col": None,
        "date_format": None,
        "day_first": None,
        "decimal_separator": ".",
        "thousands_separator": ",",
        "sign_convention": "separate_columns",
        "currency": "AUD",
        "statement_type": "bank_account",
    }
    if "Buchungstag" in sample:  # messy_bank_b.csv
        return {
            **base,
            "header_row_index": 2,
            "date_col": "Buchungstag",
            "description_col": "Verwendungszweck",
            "amount_col": "Betrag",
            "reference_col": "Referenz",
            "day_first": True,
            "decimal_separator": ",",
            "thousands_separator": ".",
            "sign_convention": "positive_is_credit",
        }
    if "Transaction Date" in sample:  # creditcard_bank_e.csv
        return {
            **base,
            "date_col": "Transaction Date",
            "description_col": "Details",
            "amount_col": "Amount",
            "day_first": False,
            "sign_convention": "positive_is_debit",
            "currency": "USD",
            "statement_type": "credit_card",
        }
    return {  # clean_bank_a.csv
        **base,
        "date_col": "Date",
        "description_col": "Description",
        "debit_col": "Debit",
        "credit_col": "Credit",
        "balance_col": "Balance",
        "reference_col": "Reference",
    }


class _FakeStreamEvent(SimpleNamespace):
    pass


class FakeChatStream:
    """Mimics client.messages.stream(): async CM + async iterator + get_final_message.

    Scripted: a turn with no tool_results in history emits a search_transactions
    tool_use; the follow-up turn answers with the tool's server-computed total.
    """

    def __init__(self, *, system, messages, tools):
        self.messages = messages
        self._final = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def _has_tool_results(self) -> bool:
        for m in self.messages:
            if isinstance(m.get("content"), list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in m["content"]
            ):
                return True
        return False

    def _last_user_text(self) -> str:
        for m in reversed(self.messages):
            if m["role"] == "user" and isinstance(m["content"], str):
                return m["content"]
        return ""

    def __aiter__(self):
        self._events = self._make_events()
        return self

    async def __anext__(self):
        if not self._events:
            raise StopAsyncIteration
        return self._events.pop(0)

    def _make_events(self):
        if self._has_tool_results():
            # Read the tool result to ground the fake answer.
            content = "{}"
            for m in reversed(self.messages):
                if isinstance(m.get("content"), list):
                    for b in m["content"]:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            content = b["content"]
                            break
                    break
            result = json.loads(content)
            text = f"You spent {result.get('total', 'N/A')} across {result.get('count', 0)} transaction(s)."
            self._final = SimpleNamespace(
                stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text=text)],
            )
            return [
                _FakeStreamEvent(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text=text))
            ]
        # First round: request a tool call derived from the question.
        question = self._last_user_text().lower()
        m = re.search(r"on ([a-z ]+)\??$", question)
        query = (m.group(1).strip() if m else question.split()[-1].strip("?")) or "uber"
        self._final = SimpleNamespace(
            stop_reason="tool_use",
            content=[
                SimpleNamespace(
                    type="tool_use",
                    id="toolu_fake_1",
                    name="search_transactions",
                    input={
                        "query": query,
                        "category": None,
                        "direction": "out",
                        "date_from": None,
                        "date_to": None,
                        "limit": 20,
                    },
                )
            ],
        )
        return []

    async def get_final_message(self):
        return self._final


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    """Deterministic offline LLM. No-op under RUN_LIVE_LLM=1."""
    if LIVE:
        yield None
        return

    from app import llm

    canned_extract = _canned_statement_extract()

    async def fake_extract_pdf_chunk(pdf_bytes: bytes, *, context_note: str = ""):
        return canned_extract

    async def fake_extract_text_chunk(text: str, *, context_note: str = ""):
        return canned_extract

    async def fake_map_csv_columns(sample: str):
        return _column_map_for(sample)

    async def fake_classify_merchants(merchants: list[dict]):
        return [
            {
                "merchant_key": m["merchant_key"],
                "category": "Others",
                "confidence": 0.4,
                "reason": "no strong signal (offline mock)",
            }
            for m in merchants
        ]

    async def fake_narrate_summary(facts_json: str):
        # The regeneration path appends a plain-text note after the JSON.
        facts, _ = json.JSONDecoder().raw_decode(facts_json)
        parts = [f"You made {facts['transaction_count']} transactions between {facts['period']}."]
        if "total_income" in facts:
            parts.append(f"You received {facts['total_income']} in income and spent {facts['total_expenses']}.")
        else:
            parts.append(f"You spent {facts['total_expenses']}.")
        if "top_spending_category" in facts:
            parts.append(
                f"Your biggest category was {facts['top_spending_category']} at {facts['top_category_amount']}."
            )
        return " ".join(parts)

    async def fake_narrate_suggestions(levers_json: str):
        levers = json.loads(levers_json)
        subs = levers.get("subscriptions_monthly_cents", 0) / 100
        return json.dumps([f"Cancelling unused subscriptions could save {subs:.2f} per month."])

    monkeypatch.setattr(llm, "extract_pdf_chunk", fake_extract_pdf_chunk)
    monkeypatch.setattr(llm, "extract_text_chunk", fake_extract_text_chunk)
    monkeypatch.setattr(llm, "map_csv_columns", fake_map_csv_columns)
    monkeypatch.setattr(llm, "classify_merchants", fake_classify_merchants)
    monkeypatch.setattr(llm, "narrate_summary", fake_narrate_summary)
    monkeypatch.setattr(llm, "narrate_suggestions", fake_narrate_suggestions)
    monkeypatch.setattr(llm, "chat_stream", lambda **kw: FakeChatStream(**kw))
    yield None


@pytest.fixture(autouse=True)
def clean_store():
    """Isolate sessions and the categorisation cache between tests."""
    from app import categorize
    from app.store import STORE

    STORE._sessions.clear()
    categorize._CACHE.clear()
    yield
    STORE._sessions.clear()


def make_txn(**kw):
    """Convenience Transaction factory for unit tests."""
    from app.models import Transaction

    defaults = dict(date=dt.date(2026, 4, 15), description="TEST", description_raw="TEST")
    defaults.update(kw)
    t = Transaction(**defaults)
    if t.amount_cents and t.debit_cents is None and t.credit_cents is None:
        if t.amount_cents < 0:
            t.debit_cents = -t.amount_cents
        else:
            t.credit_cents = t.amount_cents
    return t
