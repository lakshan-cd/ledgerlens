import asyncio
import datetime as dt

from app.insights import compute_insights
from app.models import StatementMeta, StatementType
from app.summary import build_facts, generate_summary, template_summary, verify_numbers

from .conftest import make_txn


def _setup():
    txns = []
    for month in (3, 4, 5):
        txns.append(
            make_txn(date=dt.date(2026, month, 25), description="SALARY", merchant_key="SALARY PAY", amount_cents=520000, category="Income")
        )
        txns.append(
            make_txn(date=dt.date(2026, month, 5), description="WOOLWORTHS", merchant_key="WOOLWORTHS", amount_cents=-61000, category="Groceries")
        )
    meta = StatementMeta(
        statement_type=StatementType.bank_account,
        currency="AUD",
        period_start=dt.date(2026, 3, 1),
        period_end=dt.date(2026, 5, 31),
        opening_balance_cents=100000,
    )
    ins = compute_insights(txns, meta)
    return ins, meta


def test_verifier_rejects_wrong_number(record_case):
    ins, meta = _setup()
    facts = build_facts(ins, [], meta)
    bad = "You spent 9999.42 on dining this quarter."
    offending = verify_numbers(bad, facts)
    record_case(
        "TC-SUM-01",
        "NL summary numeric verifier",
        "summary sentence containing 9999.42 — a number not present in computed facts",
        "verifier rejects it",
        f"offending={offending}",
        offending == ["9999.42"],
    )
    assert offending == ["9999.42"]


def test_verifier_accepts_correct_numbers():
    ins, meta = _setup()
    facts = build_facts(ins, [], meta)
    good = (
        f"You received {facts['total_income']} AUD and spent {facts['total_expenses']} AUD, "
        f"a savings rate of {facts['savings_rate_percent']}%."
    )
    assert verify_numbers(good, facts) == []


def test_verifier_tolerates_formatting():
    ins, meta = _setup()
    facts = build_facts(ins, [], meta)
    # 15,600.00 (thousands separators) for 15600.0 must pass
    text = f"Total income was {facts['total_income']:,.2f} AUD."
    assert verify_numbers(text, facts) == []


def test_template_fallback_renders():
    ins, meta = _setup()
    facts = build_facts(ins, [], meta)
    text = template_summary(facts)
    assert str(facts["transaction_count"]) in text
    assert verify_numbers(text, facts) == []


def test_generate_summary_with_mock(record_case):
    ins, meta = _setup()
    text, verified = asyncio.run(generate_summary(ins, [], meta))
    record_case(
        "TC-SUM-02",
        "Natural-language summary generation",
        "3-month statement facts (income 15600.00, groceries 1830.00)",
        "plain-English summary whose every number is verified against computed facts",
        f"verified={verified} text={text[:100]}...",
        verified and bool(text),
    )
    assert text
    assert verified


def test_generate_summary_falls_back_on_bad_llm(monkeypatch):
    from app import llm

    async def bad_narrator(facts_json: str):
        return "You spent 123456.78 on unicorns."  # never verifies

    monkeypatch.setattr(llm, "narrate_summary", bad_narrator)
    ins, meta = _setup()
    text, verified = asyncio.run(generate_summary(ins, [], meta))
    assert not verified  # template fallback
    facts = build_facts(ins, [], meta)
    assert verify_numbers(text, facts) == []  # fallback itself is clean
