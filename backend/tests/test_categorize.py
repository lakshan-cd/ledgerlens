import asyncio
import csv

import pytest

from app.categorize import categorize_transactions, recategorize
from app.normalize import merchant_key
from app.rules import match_rule

from .conftest import FIXTURES, make_txn


@pytest.mark.parametrize(
    ("description", "direction", "expected"),
    [
        ("NETFLIX.COM 866-579-7172", "out", "Subscriptions"),
        ("ACME CORP PTY SALARY PAYROLL", "in", "Income"),
        ("ATM WITHDRAWAL WESTFIELD 004", "out", "Cash Withdrawals"),
        ("ATM FEE", "out", "Fees"),
        ("MONTHLY ACCOUNT FEE", "out", "Fees"),
        ("WOOLWORTHS 2043 METRO", "out", "Groceries"),
        ("UBER *TRIP HELP.UBER.COM", "out", "Transport"),
        ("UBER EATS ORDER 8871", "out", "Dining"),
        ("HOME LOAN EMI PAYMENT", "out", "Loan Payments"),
        ("TRANSFER TO SAVINGS", "out", "Transfers"),
        ("AGL ELECTRICITY BILL", "out", "Utilities"),
        ("THAI PALACE RESTAURANT", "out", "Dining"),
    ],
)
def test_rule_table(description, direction, expected, record_case):
    hit = match_rule(description, direction)
    actual = hit[0] if hit else None
    record_case(
        "TC-CAT-01",
        "Rule categorisation",
        f"{description!r} ({direction})",
        expected,
        str(actual),
        actual == expected,
    )
    assert actual == expected


def test_salary_rule_is_credit_only():
    assert match_rule("SALARY ADVANCE REPAYMENT", "out") is None or match_rule("SALARY ADVANCE REPAYMENT", "out")[0] != "Income"


def test_sign_guard(record_case):
    # An LLM/rule mistake marking a debit as Income must be coerced.
    t = make_txn(description="ODD PAYROLL LOOKING DEBIT", amount_cents=-5000)
    t.category = "Income"
    t.category_source = "llm"
    from app.categorize import _sign_guard

    _sign_guard(t)
    record_case(
        "TC-CAT-02",
        "Sign-consistency guard",
        "money-out row classified as Income",
        "coerced to Others",
        t.category,
        t.category == "Others",
    )
    assert t.category == "Others"


def test_full_pipeline_uses_reasons():
    txns = [make_txn(description="NETFLIX.COM", amount_cents=-1599)]
    asyncio.run(categorize_transactions(txns))
    assert txns[0].category == "Subscriptions"
    assert txns[0].category_source == "rule"
    assert "NETFLIX" in txns[0].category_reason.upper()


def test_recategorize_user_override():
    t = make_txn(description="NETFLIX.COM", amount_cents=-1599, category="Subscriptions")
    recategorize(t, "Others")
    assert t.category == "Others"
    assert t.category_source == "user"
    with pytest.raises(ValueError):
        recategorize(t, "NotACategory")


def test_labelled_fixture_accuracy(record_case, monkeypatch):
    """Rules-tier accuracy on the 200-row labelled fixture (LLM disabled = worst case).

    The measured number is quoted in the Solution Design doc; the assertion
    keeps it from regressing.
    """
    from app import llm

    async def no_llm(merchants):
        return []

    monkeypatch.setattr(llm, "classify_merchants", no_llm)

    with open(FIXTURES / "labels.csv", newline="", encoding="utf-8") as f:
        labels = list(csv.DictReader(f))
    txns = []
    for row in labels:
        amount = 1000 if row["direction"] == "in" else -1000
        txns.append(
            make_txn(
                description=row["description"],
                description_raw=row["description"],
                merchant_key=merchant_key(row["description"]),
                amount_cents=amount,
            )
        )
    asyncio.run(categorize_transactions(txns))
    correct = sum(1 for t, row in zip(txns, labels) if t.category == row["category"])
    accuracy = correct / len(labels)
    record_case(
        "TC-CAT-03",
        "Categorisation accuracy (measured)",
        f"{len(labels)}-row labelled fixture, rules tier only (no LLM)",
        ">= 90% accuracy",
        f"{accuracy:.1%} ({correct}/{len(labels)})",
        accuracy >= 0.90,
    )
    assert accuracy >= 0.90, f"categorisation accuracy regressed: {accuracy:.1%}"
