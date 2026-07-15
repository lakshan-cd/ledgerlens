import datetime as dt

from app.insights import compute_insights
from app.models import StatementMeta, StatementType

from .conftest import make_txn


def _meta(**kw) -> StatementMeta:
    defaults = dict(
        statement_type=StatementType.bank_account,
        currency="AUD",
        period_start=dt.date(2026, 3, 1),
        period_end=dt.date(2026, 5, 31),
        opening_balance_cents=100000,
    )
    defaults.update(kw)
    return StatementMeta(**defaults)


def _three_month_txns():
    txns = []
    for month, salary_day, salary in [(3, 25, 520000), (4, 26, 520000), (5, 25, 524000)]:
        txns.append(
            make_txn(
                date=dt.date(2026, month, salary_day),
                description="ACME SALARY",
                merchant_key="ACME SALARY",
                amount_cents=salary,
                category="Income",
            )
        )
        txns.append(
            make_txn(
                date=dt.date(2026, month, 12),
                description="NETFLIX.COM",
                merchant_key="NETFLIX COM",
                amount_cents=-1599,
                category="Subscriptions",
            )
        )
        txns.append(
            make_txn(
                date=dt.date(2026, month, 5),
                description="WOOLWORTHS",
                merchant_key="WOOLWORTHS",
                amount_cents=-40000,
                category="Groceries",
            )
        )
        txns.append(
            make_txn(
                date=dt.date(2026, month, 1),
                description="TRANSFER TO SAVINGS",
                merchant_key="TRANSFER TO SAVINGS",
                amount_cents=-80000,
                category="Transfers",
            )
        )
    return sorted(txns, key=lambda t: t.date)


def test_monthly_income_expenses_savings(record_case):
    ins = compute_insights(_three_month_txns(), _meta())
    march = ins["monthly"][0]
    # expenses exclude Transfers: 15.99 + 400.00
    expected_expenses = 1599 + 40000
    record_case(
        "TC-INS-01",
        "Monthly income/expenses/savings rate",
        "3 months: salary 5200/5200/5240, Netflix 15.99, groceries 400, transfer-out 800 monthly",
        f"March: income 520000c, expenses {expected_expenses}c (transfer excluded), savings rate ~0.92",
        f"income={march['income_cents']} expenses={march['expenses_cents']} rate={march['savings_rate']}",
        march["income_cents"] == 520000 and march["expenses_cents"] == expected_expenses,
    )
    assert march["income_cents"] == 520000
    assert march["expenses_cents"] == expected_expenses
    assert 0.9 < march["savings_rate"] < 0.93
    assert ins["totals"]["transaction_count"] == 12


def test_recurring_detection_with_jitter(record_case):
    ins = compute_insights(_three_month_txns(), _meta())
    recurring = {r["merchant_key"]: r for r in ins["recurring"]}
    salary = recurring.get("ACME SALARY")
    netflix = recurring.get("NETFLIX COM")
    record_case(
        "TC-INS-02",
        "Recurring payment detection",
        "salary on 25th/26th/25th with amounts 5200/5200/5240; Netflix monthly 15.99",
        "both detected as monthly recurring despite day/amount jitter",
        f"salary={salary is not None and salary['cadence']} netflix={netflix is not None and netflix['cadence']}",
        bool(salary and netflix),
    )
    assert salary and salary["cadence"] == "monthly" and salary["direction"] == "in"
    assert netflix and netflix["cadence"] == "monthly"
    assert netflix["typical_amount_cents"] == 1599
    assert salary["next_expected_date"] > "2026-05-25"


def test_two_occurrence_recurring_detected():
    txns = [
        make_txn(date=dt.date(2026, 4, 3), description="SPOTIFY", merchant_key="SPOTIFY", amount_cents=-1199, category="Subscriptions"),
        make_txn(date=dt.date(2026, 5, 3), description="SPOTIFY", merchant_key="SPOTIFY", amount_cents=-1199, category="Subscriptions"),
    ]
    ins = compute_insights(txns, _meta())
    assert any(r["merchant_key"] == "SPOTIFY" for r in ins["recurring"])


def test_monthly_spike_detected(record_case):
    txns = _three_month_txns()
    # May dining blowout vs ~nothing in Mar/Apr
    for day in (5, 17, 24):
        txns.append(
            make_txn(
                date=dt.date(2026, 5, day),
                description="HARBOURSIDE GRILL",
                merchant_key="HARBOURSIDE GRILL",
                amount_cents=-15000,
                category="Dining",
            )
        )
    txns.append(make_txn(date=dt.date(2026, 3, 8), description="CAFE", merchant_key="CAFE", amount_cents=-2000, category="Dining"))
    txns.append(make_txn(date=dt.date(2026, 4, 8), description="CAFE", merchant_key="CAFE", amount_cents=-2200, category="Dining"))
    ins = compute_insights(txns, _meta())
    dining_spikes = [s for s in ins["spikes"] if s["category"] == "Dining"]
    record_case(
        "TC-INS-03",
        "Unusual spike detection",
        "Dining: 20.00, 22.00, then 470.00 in May",
        "May flagged as a Dining spike with driver transactions",
        f"spikes={[(s['month'], s['amount_cents']) for s in dining_spikes]}",
        any(s["month"] == "2026-05" for s in dining_spikes),
    )
    assert any(s["month"] == "2026-05" for s in dining_spikes)
    assert all(s["driver_txn_ids"] for s in dining_spikes)


def test_single_month_fallback_spike():
    txns = [
        make_txn(date=dt.date(2026, 4, i + 1), description="CAFE", merchant_key="CAFE", amount_cents=-1000 - i, category="Dining")
        for i in range(8)
    ]
    txns.append(
        make_txn(date=dt.date(2026, 4, 20), description="BANQUET HALL DINNER", merchant_key="BANQUET", amount_cents=-50000, category="Dining")
    )
    ins = compute_insights(txns, _meta(period_end=dt.date(2026, 4, 30)))
    assert any(s["kind"] == "transaction" and s["amount_cents"] == 50000 for s in ins["spikes"])


def test_cashflow_view_and_continuity():
    txns = _three_month_txns()
    ins = compute_insights(txns, _meta())
    monthly = ins["monthly"]
    assert monthly[0]["opening_cents"] == 100000
    for a, b in zip(monthly, monthly[1:]):
        assert a["closing_cents"] == b["opening_cents"]
    assert ins["cashflow_continuity_breaks"] == []
    net = monthly[0]["inflows_cents"] - monthly[0]["outflows_cents"]
    assert monthly[0]["net_cents"] == net


def test_credit_card_semantics():
    txns = [
        make_txn(date=dt.date(2026, 4, 3), description="STORE PURCHASE", amount_cents=-5000, category="Groceries"),
        make_txn(date=dt.date(2026, 4, 20), description="PAYMENT RECEIVED", amount_cents=45000, category="Transfers"),
    ]
    meta = _meta(statement_type=StatementType.credit_card, opening_balance_cents=None)
    ins = compute_insights(txns, meta)
    assert ins["totals"]["income_cents"] is None
    assert ins["totals"]["savings_rate"] is None
    assert ins["monthly"][0]["savings_rate"] is None
