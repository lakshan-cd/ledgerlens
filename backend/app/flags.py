"""The 7 bonus detectors. All deterministic pandas/python over categorised
transactions + the InsightsBundle; results are chat-queryable via get_insights.

Alert shape: {id, type, severity: info|warn|high, title, detail, txn_ids, data}
"""

from __future__ import annotations

import datetime as dt
import re
import statistics
from collections import defaultdict

from .insights import CADENCE_BANDS
from .models import StatementMeta, StatementType, Transaction
from .normalize import format_cents

_FEE_RE = re.compile(
    r"\b(FEE|CHG|CHARGE|COMMISSION|PENALTY|MARKUP|AMC|SMS|MAINTENANCE|OVERDRAFT|NSF|SURCHARGE)\b",
    re.IGNORECASE,
)
_AVOIDABLE_FEE_RE = re.compile(r"\b(ATM|LATE|OVERDRAFT|NSF|INTL|INTERNATIONAL|FOREIGN|MARKUP)\b", re.IGNORECASE)
_FAILED_RE = re.compile(
    r"\b(REVERSAL|REVERSED|RETURNED|RTN|BOUNCE(D)?|FAILED|DISHONOUR(ED)?|DISHONOR(ED)?|CHARGEBACK|DECLINED|UNPAID)\b",
    re.IGNORECASE,
)

DUPLICATE_WINDOW_DAYS = 3
REVERSAL_WINDOW_DAYS = 3
CASH_HEAVY_SHARE = 0.25
DTI_CAP = 0.40  # standard debt-to-income affordability heuristic


def _fmt(cents: int, currency: str) -> str:
    return format_cents(cents, currency)


# ---------------------------------------------------------------------------
# 1. Duplicate charges
# ---------------------------------------------------------------------------


def detect_duplicates(txns: list[Transaction], recurring: list[dict], currency: str) -> list[dict]:
    cadence_by_key: dict[str, tuple[int, int]] = {}
    for r in recurring:
        band = next(((lo, hi) for name, lo, hi in CADENCE_BANDS if name == r["cadence"]), None)
        if band:
            cadence_by_key[r["merchant_key"]] = band

    groups: dict[tuple[str, int], list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.amount_cents < 0 and t.merchant_key:
            groups[(t.merchant_key, t.amount_cents)].append(t)

    alerts: list[dict] = []
    for (key, amount), group in groups.items():
        if len(group) < 2:
            continue
        group.sort(key=lambda t: t.date)
        for a, b in zip(group, group[1:]):
            gap = (b.date - a.date).days
            if gap > DUPLICATE_WINDOW_DAYS:
                continue
            band = cadence_by_key.get(key)
            if band and band[0] <= gap <= band[1]:
                continue  # expected cadence (e.g. a genuine weekly charge), not a duplicate
            alerts.append(
                {
                    "id": f"dup-{a.txn_id}",
                    "type": "duplicate_charge",
                    "severity": "high",
                    "title": f"Possible duplicate charge: {key.title()}",
                    "detail": (
                        f"{_fmt(-amount, currency)} charged twice within {gap} day(s) "
                        f"({a.date.isoformat()} and {b.date.isoformat()}). "
                        "If unintended, this is usually refundable."
                    ),
                    "txn_ids": [a.txn_id, b.txn_id],
                    "data": {"amount_cents": -amount, "gap_days": gap},
                }
            )
    return alerts


# ---------------------------------------------------------------------------
# 2. Hidden / bank fees
# ---------------------------------------------------------------------------


def detect_fees(txns: list[Transaction], currency: str) -> list[dict]:
    fee_txns = [
        t
        for t in txns
        if t.amount_cents < 0 and (t.category == "Fees" or _FEE_RE.search(t.description))
    ]
    if not fee_txns:
        return []
    total = -sum(t.amount_cents for t in fee_txns)
    largest = max(fee_txns, key=lambda t: -t.amount_cents)
    avoidable = [t for t in fee_txns if _AVOIDABLE_FEE_RE.search(t.description)]
    detail = (
        f"You paid {_fmt(total, currency)} in bank fees across {len(fee_txns)} charge(s). "
        f"Largest: {_fmt(-largest.amount_cents, currency)} ({largest.description})."
    )
    if avoidable:
        detail += f" {len(avoidable)} look avoidable (ATM/late/overdraft/foreign-exchange fees)."
    return [
        {
            "id": "fees-total",
            "type": "hidden_fees",
            "severity": "warn" if total >= 1000 else "info",
            "title": f"Bank fees: {_fmt(total, currency)}",
            "detail": detail,
            "txn_ids": [t.txn_id for t in fee_txns],
            "data": {
                "total_cents": total,
                "count": len(fee_txns),
                "avoidable_count": len(avoidable),
                "avoidable_cents": -sum(t.amount_cents for t in avoidable),
            },
        }
    ]


# ---------------------------------------------------------------------------
# 3. Failed / returned transactions (incl. reversal pairs)
# ---------------------------------------------------------------------------


def detect_failed(txns: list[Transaction], currency: str) -> list[dict]:
    alerts: list[dict] = []
    keyword_hits = [t for t in txns if _FAILED_RE.search(t.description)]
    for t in keyword_hits:
        t.flags.append("failed_or_returned")

    # Reversal pairs: a debit followed within N days by an equal-amount credit, same merchant.
    linked: set[str] = set()
    debits = [t for t in txns if t.amount_cents < 0 and t.merchant_key]
    credits_by_key: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.amount_cents > 0 and t.merchant_key:
            credits_by_key[t.merchant_key].append(t)
    for d in debits:
        for c in credits_by_key.get(d.merchant_key, []):
            if c.txn_id in linked or d.txn_id in linked:
                continue
            if c.amount_cents == -d.amount_cents and 0 <= (c.date - d.date).days <= REVERSAL_WINDOW_DAYS:
                linked.update({d.txn_id, c.txn_id})
                alerts.append(
                    {
                        "id": f"rev-{d.txn_id}",
                        "type": "failed_transaction",
                        "severity": "info",
                        "title": f"Reversed transaction: {d.merchant_key.title()}",
                        "detail": (
                            f"{_fmt(-d.amount_cents, currency)} on {d.date.isoformat()} was "
                            f"reversed on {c.date.isoformat()} — likely a failed or refunded payment."
                        ),
                        "txn_ids": [d.txn_id, c.txn_id],
                        "data": {"amount_cents": -d.amount_cents},
                    }
                )
                break

    unlinked = [t for t in keyword_hits if t.txn_id not in linked]
    if unlinked:
        alerts.append(
            {
                "id": "failed-keywords",
                "type": "failed_transaction",
                "severity": "warn",
                "title": f"{len(unlinked)} failed/returned transaction(s) flagged",
                "detail": "These rows mention a reversal, return, bounce, or dishonour: "
                + "; ".join(t.description[:40] for t in unlinked[:4]),
                "txn_ids": [t.txn_id for t in unlinked],
                "data": {"count": len(unlinked)},
            }
        )
    return alerts


# ---------------------------------------------------------------------------
# 4. Salary consistency
# ---------------------------------------------------------------------------


def analyze_salary(insights: dict, meta: StatementMeta, currency: str) -> list[dict]:
    if meta.statement_type == StatementType.credit_card:
        return []
    months: list[str] = insights["months"]
    candidates = [
        r
        for r in insights["recurring"]
        if r["direction"] == "in"
        and r["category"] == "Income"  # a monthly self-transfer can never be crowned salary
        and r["cadence"] in ("weekly", "biweekly", "monthly")
    ]
    if not candidates:
        return []
    salary = max(candidates, key=lambda r: r["typical_amount_cents"])

    # Which statement months contain a salary hit? (dates attached by run_detectors)
    salary_months = set()
    salary_days = []
    for iso in salary.get("_dates") or []:
        d = dt.date.fromisoformat(iso)
        salary_months.add(d.strftime("%Y-%m"))
        salary_days.append(d.day)
    missing = [m for m in months if m not in salary_months] if salary_months else []
    drift = (max(salary_days) - min(salary_days)) if len(salary_days) >= 2 else 0

    if salary_months:
        verdict = (
            f"Salary of ~{_fmt(salary['typical_amount_cents'], currency)} "
            f"({salary['cadence']}) arrived in {len(salary_months)}/{len(months)} month(s)"
            + (f" — missing in {', '.join(missing)}" if missing else " — every month, on schedule")
            + (f"; pay-day varies by {drift} day(s)." if drift > 3 else ".")
        )
    else:
        verdict = f"Recurring income detected from {salary['merchant']}."
    return [
        {
            "id": "salary",
            "type": "salary_consistency",
            "severity": "warn" if missing else "info",
            "title": "Salary consistency",
            "detail": verdict,
            "txn_ids": salary["txn_ids"],
            "data": {
                "typical_amount_cents": salary["typical_amount_cents"],
                "cadence": salary["cadence"],
                "months_present": sorted(salary_months),
                "months_missing": missing,
                "payday_drift_days": drift,
            },
        }
    ]


# ---------------------------------------------------------------------------
# 5. Cash-heavy behaviour
# ---------------------------------------------------------------------------


def detect_cash_heavy(insights: dict, txns: list[Transaction], currency: str) -> list[dict]:
    monthly_cash: dict[str, int] = defaultdict(int)
    for t in txns:
        if t.category == "Cash Withdrawals" and t.amount_cents < 0:
            monthly_cash[t.date.strftime("%Y-%m")] += -t.amount_cents
    if not monthly_cash:
        return []
    shares = []
    for m in insights["monthly"]:
        cash = monthly_cash.get(m["month"], 0)
        if m["expenses_cents"]:
            shares.append((m["month_label"], cash, cash / m["expenses_cents"]))
    heavy = [(label, cash, share) for label, cash, share in shares if share > CASH_HEAVY_SHARE]
    rising = len(shares) >= 3 and all(a[2] <= b[2] for a, b in zip(shares, shares[1:]))
    if not heavy and not rising:
        return []
    total_cash = sum(monthly_cash.values())
    worst = max(shares, key=lambda s: s[2])
    return [
        {
            "id": "cash-heavy",
            "type": "cash_heavy",
            "severity": "warn",
            "title": "Cash-heavy spending",
            "detail": (
                f"{_fmt(total_cash, currency)} withdrawn as cash. In {worst[0]}, cash was "
                f"{worst[2]:.0%} of your spending. Cash can't be itemised, so a growing share "
                "of your budget is untracked."
            ),
            "txn_ids": [t.txn_id for t in txns if t.category == "Cash Withdrawals"],
            "data": {
                "total_cash_cents": total_cash,
                "worst_month": worst[0],
                "worst_share": round(worst[2], 4),
                "monthly_shares": [
                    {"month_label": label, "cash_cents": cash, "share": round(share, 4)}
                    for label, cash, share in shares
                ],
                "rising_trend": rising,
            },
        }
    ]


# ---------------------------------------------------------------------------
# 6. Loan affordability (illustrative)
# ---------------------------------------------------------------------------


def estimate_affordability(insights: dict, meta: StatementMeta, currency: str) -> list[dict]:
    if meta.statement_type == StatementType.credit_card:
        return []
    incomes = [m["income_cents"] for m in insights["monthly"] if m["income_cents"]]
    expenses = [m["expenses_cents"] for m in insights["monthly"]]
    if not incomes:
        return []
    median_income = int(statistics.median(incomes))
    median_expenses = int(statistics.median(expenses)) if expenses else 0
    surplus = median_income - median_expenses
    existing_emis = sum(
        r["typical_amount_cents"]
        for r in insights["recurring"]
        if r["category"] == "Loan Payments" and r["cadence"] == "monthly"
    )
    max_emi = max(0, int(DTI_CAP * median_income) - existing_emis)

    # Illustrative principal at 8% p.a. over 20 years: P = EMI * (1 - (1+r)^-n) / r
    r = 0.08 / 12
    n = 20 * 12
    principal = int(max_emi * (1 - (1 + r) ** -n) / r) if max_emi > 0 else 0
    return [
        {
            "id": "affordability",
            "type": "loan_affordability",
            "severity": "info",
            "title": "Loan affordability (illustrative)",
            "detail": (
                f"With a median monthly income of {_fmt(median_income, currency)} and the standard "
                f"{DTI_CAP:.0%} debt-to-income cap, you could service a repayment of about "
                f"{_fmt(max_emi, currency)}/month"
                + (f" (existing loan payments of {_fmt(existing_emis, currency)}/month deducted)" if existing_emis else "")
                + f" — roughly {_fmt(principal, currency)} of borrowing at 8% over 20 years. "
                "Illustrative estimate only, not credit advice."
            ),
            "txn_ids": [],
            "data": {
                "median_income_cents": median_income,
                "median_expenses_cents": median_expenses,
                "monthly_surplus_cents": surplus,
                "existing_emi_cents": existing_emis,
                "max_emi_cents": max_emi,
                "dti_cap": DTI_CAP,
                "example_rate": 0.08,
                "example_years": 20,
                "example_principal_cents": principal,
            },
        }
    ]


# ---------------------------------------------------------------------------
# 7. Saving-suggestion levers (deterministic; Claude narrates elsewhere)
# ---------------------------------------------------------------------------


def compute_saving_levers(insights: dict, alerts: list[dict], currency: str) -> dict:
    monthly_subs = sum(
        r["typical_amount_cents"]
        for r in insights["recurring"]
        if r["direction"] == "out" and r["category"] == "Subscriptions" and r["cadence"] in ("weekly", "biweekly", "monthly")
    )
    fee_alert = next((a for a in alerts if a["type"] == "hidden_fees"), None)
    dup_total = sum(a["data"]["amount_cents"] for a in alerts if a["type"] == "duplicate_charge")

    dining_by_month = {
        m: cats.get("Dining", 0) for m, cats in insights.get("by_category_month", {}).items()
    }
    dining_values = [v for v in dining_by_month.values() if v > 0]
    dining_delta = 0
    if len(dining_values) >= 2:
        dining_delta = max(dining_values) - int(statistics.median(dining_values))

    cash_alert = next((a for a in alerts if a["type"] == "cash_heavy"), None)

    return {
        "currency": currency,
        "subscriptions_monthly_cents": monthly_subs,
        "subscriptions": [
            {"merchant": r["merchant"], "amount_cents": r["typical_amount_cents"], "cadence": r["cadence"]}
            for r in insights["recurring"]
            if r["direction"] == "out" and r["category"] == "Subscriptions"
        ],
        "fees_total_cents": fee_alert["data"]["total_cents"] if fee_alert else 0,
        "fees_avoidable_cents": fee_alert["data"]["avoidable_cents"] if fee_alert else 0,
        "duplicate_refundable_cents": dup_total,
        "dining_spike_delta_cents": dining_delta,
        "cash_untracked_cents": cash_alert["data"]["total_cash_cents"] if cash_alert else 0,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run_detectors(txns: list[Transaction], insights: dict, meta: StatementMeta) -> list[dict]:
    currency = meta.currency
    # salary analysis needs the dates behind each recurring stream
    txn_dates = {t.txn_id: t.date.isoformat() for t in txns}
    for r in insights["recurring"]:
        r["_dates"] = [txn_dates[i] for i in r["txn_ids"] if i in txn_dates]

    alerts: list[dict] = []
    alerts += detect_duplicates(txns, insights["recurring"], currency)
    alerts += detect_fees(txns, currency)
    alerts += detect_failed(txns, currency)
    alerts += analyze_salary(insights, meta, currency)
    alerts += detect_cash_heavy(insights, txns, currency)
    alerts += estimate_affordability(insights, meta, currency)

    for r in insights["recurring"]:
        r.pop("_dates", None)

    severity_rank = {"high": 0, "warn": 1, "info": 2}
    alerts.sort(key=lambda a: severity_rank.get(a["severity"], 3))
    return alerts
