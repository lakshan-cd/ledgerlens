import datetime as dt

from app.flags import (
    compute_saving_levers,
    detect_cash_heavy,
    detect_duplicates,
    detect_failed,
    detect_fees,
    estimate_affordability,
    run_detectors,
)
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


def test_duplicate_charge_detected(record_case):
    txns = [
        make_txn(date=dt.date(2026, 4, 21), description="CLOUDSTREAM", merchant_key="CLOUDSTREAM", amount_cents=-1999),
        make_txn(date=dt.date(2026, 4, 22), description="CLOUDSTREAM", merchant_key="CLOUDSTREAM", amount_cents=-1999),
    ]
    alerts = detect_duplicates(txns, recurring=[], currency="AUD")
    record_case(
        "TC-FLAG-01",
        "Duplicate charge detection (bonus)",
        "same merchant + same 19.99 amount, 1 day apart",
        "one duplicate_charge alert linking both rows",
        f"{len(alerts)} alert(s), txn_ids={alerts[0]['txn_ids'] if alerts else []}",
        len(alerts) == 1,
    )
    assert len(alerts) == 1
    assert set(alerts[0]["txn_ids"]) == {txns[0].txn_id, txns[1].txn_id}


def test_weekly_cadence_not_flagged_as_duplicate():
    txns = [
        make_txn(date=dt.date(2026, 4, d), description="GYM", merchant_key="GYM", amount_cents=-2990)
        for d in (1, 8, 15, 22)
    ]
    recurring = [{"merchant_key": "GYM", "cadence": "weekly"}]
    assert detect_duplicates(txns, recurring, "AUD") == []


def test_double_charged_subscription_still_flagged():
    # Monthly cadence, but charged twice 1 day apart — must be flagged.
    txns = [
        make_txn(date=dt.date(2026, 4, 12), description="NETFLIX", merchant_key="NETFLIX", amount_cents=-1599),
        make_txn(date=dt.date(2026, 4, 13), description="NETFLIX", merchant_key="NETFLIX", amount_cents=-1599),
    ]
    recurring = [{"merchant_key": "NETFLIX", "cadence": "monthly"}]
    assert len(detect_duplicates(txns, recurring, "AUD")) == 1


def test_fees_identified(record_case):
    txns = [
        make_txn(description="MONTHLY ACCOUNT FEE", amount_cents=-500, category="Fees"),
        make_txn(description="ATM FEE", amount_cents=-250, category="Fees"),
        make_txn(description="OVERDRAFT FEE", amount_cents=-1500, category="Fees"),
        make_txn(description="WOOLWORTHS", amount_cents=-4000, category="Groceries"),
    ]
    alerts = detect_fees(txns, "AUD")
    record_case(
        "TC-FLAG-02",
        "Hidden fee identification (bonus)",
        "account fee 5.00 + ATM fee 2.50 + overdraft 15.00 among groceries",
        "hidden_fees alert totalling 22.50 with avoidable tags",
        alerts[0]["detail"] if alerts else "none",
        bool(alerts) and alerts[0]["data"]["total_cents"] == 2250,
    )
    assert alerts[0]["data"]["total_cents"] == 2250
    assert alerts[0]["data"]["count"] == 3
    assert alerts[0]["data"]["avoidable_count"] == 2  # ATM + overdraft


def test_reversal_pair_linked(record_case):
    txns = [
        make_txn(date=dt.date(2026, 4, 16), description="AMAZON MKTPLACE", merchant_key="AMAZON MKTPLACE", amount_cents=-8999),
        make_txn(date=dt.date(2026, 4, 18), description="AMAZON MKTPLACE", merchant_key="AMAZON MKTPLACE", amount_cents=8999),
    ]
    alerts = detect_failed(txns, "AUD")
    pair = [a for a in alerts if a["type"] == "failed_transaction" and len(a["txn_ids"]) == 2]
    record_case(
        "TC-FLAG-03",
        "Failed/returned transaction flagging (bonus)",
        "89.99 debit followed 2 days later by equal credit, same merchant",
        "reversal pair linked in one alert",
        f"{len(pair)} linked pair(s)",
        len(pair) == 1,
    )
    assert len(pair) == 1


def test_dishonour_keyword_flagged():
    txns = [make_txn(description="DIRECT DEBIT DISHONOURED INSUFFICIENT FUNDS", amount_cents=-4500)]
    alerts = detect_failed(txns, "AUD")
    assert any("failed_or_returned" in t.flags for t in txns)
    assert alerts


def test_salary_consistency(record_case):
    txns = []
    for month, day, amount in [(3, 25, 520000), (4, 26, 520000), (5, 25, 524000)]:
        txns.append(
            make_txn(
                date=dt.date(2026, month, day),
                description="ACME SALARY",
                merchant_key="ACME SALARY",
                amount_cents=amount,
                category="Income",
            )
        )
    meta = _meta()
    ins = compute_insights(txns, meta)
    alerts = run_detectors(txns, ins, meta)
    salary = next((a for a in alerts if a["type"] == "salary_consistency"), None)
    record_case(
        "TC-FLAG-04",
        "Salary consistency analysis (bonus)",
        "monthly salary in all 3 statement months, 1-day payday drift",
        "salary detected, present every month, no missing months",
        salary["detail"] if salary else "none",
        bool(salary) and salary["data"]["months_missing"] == [],
    )
    assert salary is not None
    assert salary["data"]["months_missing"] == []
    assert salary["data"]["cadence"] == "monthly"


def test_transfers_never_crowned_salary():
    txns = []
    for month in (3, 4, 5):
        txns.append(
            make_txn(
                date=dt.date(2026, month, 25),
                description="TRANSFER FROM JOINT ACC",
                merchant_key="TRANSFER FROM JOINT ACC",
                amount_cents=600000,
                category="Transfers",
            )
        )
    meta = _meta()
    ins = compute_insights(txns, meta)
    alerts = run_detectors(txns, ins, meta)
    assert not any(a["type"] == "salary_consistency" for a in alerts)


def test_cash_heavy_alert(record_case):
    txns = []
    for month in (3, 4, 5):
        txns.append(
            make_txn(
                date=dt.date(2026, month, 10),
                description="ATM WITHDRAWAL",
                merchant_key="ATM WITHDRAWAL",
                amount_cents=-40000,
                category="Cash Withdrawals",
            )
        )
        txns.append(
            make_txn(date=dt.date(2026, month, 5), description="WOOLWORTHS", merchant_key="WOOLWORTHS", amount_cents=-60000, category="Groceries")
        )
    ins = compute_insights(txns, _meta())
    alerts = detect_cash_heavy(ins, txns, "AUD")
    record_case(
        "TC-FLAG-05",
        "Cash-heavy behaviour alert (bonus)",
        "cash withdrawals = 40% of monthly spending, 3 months",
        "cash_heavy alert with worst-month share 40%",
        alerts[0]["detail"] if alerts else "none",
        bool(alerts) and alerts[0]["data"]["worst_share"] == 0.4,
    )
    assert alerts and alerts[0]["data"]["worst_share"] == 0.4


def test_affordability_estimate(record_case):
    txns = []
    for month in (3, 4, 5):
        txns.append(
            make_txn(date=dt.date(2026, month, 25), description="SALARY", merchant_key="SALARY PAY", amount_cents=520000, category="Income")
        )
        txns.append(
            make_txn(date=dt.date(2026, month, 3), description="HOME LOAN EMI", merchant_key="HOME LOAN EMI", amount_cents=-145000, category="Loan Payments")
        )
        txns.append(
            make_txn(date=dt.date(2026, month, 5), description="WOOLWORTHS", merchant_key="WOOLWORTHS", amount_cents=-60000, category="Groceries")
        )
    meta = _meta()
    ins = compute_insights(txns, meta)
    alerts = estimate_affordability(ins, meta, "AUD")
    data = alerts[0]["data"]
    expected_max_emi = int(0.40 * 520000) - 145000  # DTI cap minus existing EMI
    record_case(
        "TC-FLAG-06",
        "Loan affordability estimate (bonus)",
        "median income 5200.00/m, existing EMI 1450.00/m, 40% DTI cap",
        f"max additional repayment {expected_max_emi} cents/month",
        f"max_emi={data['max_emi_cents']} principal~{data['example_principal_cents']}",
        data["max_emi_cents"] == expected_max_emi,
    )
    assert data["max_emi_cents"] == expected_max_emi
    assert data["example_principal_cents"] > 0


def test_saving_levers(record_case):
    txns = []
    for month in (3, 4, 5):
        txns.append(
            make_txn(date=dt.date(2026, month, 12), description="NETFLIX.COM", merchant_key="NETFLIX COM", amount_cents=-1599, category="Subscriptions")
        )
    meta = _meta()
    ins = compute_insights(txns, meta)
    alerts = run_detectors(txns, ins, meta)
    levers = compute_saving_levers(ins, alerts, "AUD")
    record_case(
        "TC-FLAG-07",
        "Personalised saving suggestions (bonus)",
        "Netflix 15.99 monthly recurring",
        "subscriptions lever = 1599 cents/month",
        f"levers={levers['subscriptions_monthly_cents']}",
        levers["subscriptions_monthly_cents"] == 1599,
    )
    assert levers["subscriptions_monthly_cents"] == 1599
    assert levers["subscriptions"][0]["merchant"].startswith("Netflix")
