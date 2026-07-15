"""Deterministic insights engine. One pass -> InsightsBundle (plain dict, JSON-safe).

Every number the product displays, narrates, or speaks in chat comes from here
(or from flags.py, which builds on these primitives). All money is integer cents.

Definitions (documented in the Data Dictionary):
- income        = credits categorised Income (salary, interest, refunds from tax etc.)
- other_inflows = credits that are neither Income nor Transfers (e.g. merchant refunds)
- expenses      = debits excluding Transfers (moving your own money isn't spending)
- savings_rate  = (income - expenses) / income, null when income == 0
Credit-card statements get charges/payments semantics instead (no savings rate).
"""

from __future__ import annotations

import datetime as dt
import statistics

import pandas as pd

from .models import StatementMeta, StatementType, Transaction

CADENCE_BANDS = [
    ("weekly", 6, 8),
    ("biweekly", 13, 16),
    ("monthly", 27, 34),
    ("quarterly", 85, 95),
    ("annual", 355, 375),
]

RECURRING_AMOUNT_TOLERANCE = 0.20  # ±20% of the median amount
SPIKE_MIN_CENTS = 2000  # ignore spikes under 20 currency units


def to_dataframe(txns: list[Transaction]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "txn_id": [t.txn_id for t in txns],
            "date": [pd.Timestamp(t.date) for t in txns],
            "month": [t.date.strftime("%Y-%m") for t in txns],
            "description": [t.description for t in txns],
            "merchant_key": [t.merchant_key for t in txns],
            "amount_cents": [t.amount_cents for t in txns],
            "debit_cents": [t.debit_cents or 0 for t in txns],
            "credit_cents": [t.credit_cents or 0 for t in txns],
            "balance_cents": [t.balance_cents for t in txns],
            "category": [t.category for t in txns],
        }
    )


def _month_label(month: str) -> str:
    return dt.datetime.strptime(month, "%Y-%m").strftime("%b %Y")


def _detect_recurring(df: pd.DataFrame) -> list[dict]:
    out: list[dict] = []
    for key, g in df[df["merchant_key"] != ""].groupby("merchant_key"):
        if len(g) < 2:
            continue
        amounts = [abs(int(a)) for a in g["amount_cents"]]
        median_amount = int(statistics.median(amounts))
        if median_amount == 0:
            continue
        fitting = [a for a in amounts if abs(a - median_amount) <= RECURRING_AMOUNT_TOLERANCE * median_amount]
        if len(fitting) < 2:
            continue
        dates = sorted(g["date"].dt.date.tolist())
        gaps = [(b - a).days for a, b in zip(dates, dates[1:]) if (b - a).days > 0]
        if not gaps:
            continue
        median_gap = statistics.median(gaps)
        cadence = next((name for name, lo, hi in CADENCE_BANDS if lo <= median_gap <= hi), None)
        if cadence is None:
            continue
        # Most gaps must fit the band (tolerate one irregular gap on longer histories).
        _, lo, hi = next(b for b in CADENCE_BANDS if b[0] == cadence)
        fitting_gaps = sum(1 for gp in gaps if lo <= gp <= hi)
        if fitting_gaps < max(1, len(gaps) - 1):
            continue
        direction = "in" if g["amount_cents"].median() >= 0 else "out"
        out.append(
            {
                "merchant": key.title(),
                "merchant_key": key,
                "cadence": cadence,
                "typical_amount_cents": median_amount,
                "direction": direction,
                "occurrences": len(g),
                "category": g["category"].mode().iat[0],
                "last_date": dates[-1].isoformat(),
                "next_expected_date": (dates[-1] + dt.timedelta(days=int(median_gap))).isoformat(),
                "txn_ids": g["txn_id"].tolist(),
            }
        )
    out.sort(key=lambda r: r["typical_amount_cents"], reverse=True)
    return out


def _detect_spikes(df: pd.DataFrame, months: list[str]) -> list[dict]:
    spikes: list[dict] = []
    spend = df[(df["amount_cents"] < 0) & (df["category"] != "Transfers")].copy()
    spend["spend_cents"] = -spend["amount_cents"]
    if spend.empty:
        return spikes

    if len(months) >= 2:
        pivot = spend.pivot_table(
            index="month", columns="category", values="spend_cents", aggfunc="sum", fill_value=0
        )
        for category in pivot.columns:
            series = pivot[category]
            for month in series.index:
                value = int(series[month])
                others = [int(v) for m, v in series.items() if m != month]
                if not others or value < SPIKE_MIN_CENTS:
                    continue
                if len(series) >= 4:
                    q1, q3 = pd.Series(others).quantile([0.25, 0.75])
                    threshold = float(pd.Series(others).median()) + 1.5 * float(q3 - q1)
                    is_spike = value > threshold and value > 1.2 * max(others)
                else:
                    mean_others = sum(others) / len(others)
                    is_spike = mean_others > 0 and value > 1.75 * mean_others
                if is_spike:
                    drivers = spend[(spend["month"] == month) & (spend["category"] == category)]
                    drivers = drivers.nlargest(3, "spend_cents")
                    baseline = int(statistics.median(others))
                    spikes.append(
                        {
                            "kind": "monthly",
                            "category": category,
                            "month": month,
                            "month_label": _month_label(month),
                            "amount_cents": value,
                            "baseline_cents": baseline,
                            "driver_txn_ids": drivers["txn_id"].tolist(),
                        }
                    )
    else:
        # Single-month statement: intra-month outliers via modified z-score (MAD).
        for category, g in spend.groupby("category"):
            values = g["spend_cents"].astype(float)
            if len(values) < 4:
                continue
            median = float(values.median())
            mad = float((values - median).abs().median())
            if mad == 0:
                continue
            p95 = float(values.quantile(0.95))
            for _, row in g.iterrows():
                x = float(row["spend_cents"])
                mz = 0.6745 * abs(x - median) / mad
                if mz > 3.5 and x >= p95 and x >= SPIKE_MIN_CENTS:
                    spikes.append(
                        {
                            "kind": "transaction",
                            "category": category,
                            "month": row["month"],
                            "month_label": _month_label(row["month"]),
                            "amount_cents": int(x),
                            "baseline_cents": int(median),
                            "driver_txn_ids": [row["txn_id"]],
                        }
                    )
    spikes.sort(key=lambda s: s["amount_cents"], reverse=True)
    return spikes[:8]


def compute_insights(txns: list[Transaction], meta: StatementMeta) -> dict:
    df = to_dataframe(txns)
    is_card = meta.statement_type == StatementType.credit_card
    months = sorted(df["month"].unique().tolist())

    # ---- monthly table ----
    monthly: list[dict] = []
    opening_carry = meta.opening_balance_cents
    for month in months:
        g = df[df["month"] == month]
        income = int(g[(g["category"] == "Income") & (g["amount_cents"] > 0)]["amount_cents"].sum())
        other_inflows = int(
            g[(g["amount_cents"] > 0) & (~g["category"].isin(["Income", "Transfers"]))]["amount_cents"].sum()
        )
        expenses = int(-g[(g["amount_cents"] < 0) & (g["category"] != "Transfers")]["amount_cents"].sum())
        inflows = int(g[g["amount_cents"] > 0]["amount_cents"].sum())
        outflows = int(-g[g["amount_cents"] < 0]["amount_cents"].sum())
        net = inflows - outflows

        balances = g["balance_cents"].dropna()
        if len(balances):
            closing = int(balances.iloc[-1])
            first_bal = int(balances.iloc[0])
            first_amt_idx = g[g["balance_cents"].notna()].index[0]
            opening = first_bal - int(g.loc[first_amt_idx, "amount_cents"])
            # include any leading null-balance rows
            lead = g.loc[: first_amt_idx - 1] if first_amt_idx > g.index[0] else None
            if lead is not None and len(lead):
                opening -= int(lead["amount_cents"].sum())
        elif opening_carry is not None:
            opening = opening_carry
            closing = opening + net
        else:
            opening = None
            closing = None
        opening_carry = closing

        savings_rate = round((income - expenses) / income, 4) if (income > 0 and not is_card) else None
        monthly.append(
            {
                "month": month,
                "month_label": _month_label(month),
                "income_cents": None if is_card else income,
                "other_inflows_cents": other_inflows,
                "expenses_cents": expenses,
                "inflows_cents": inflows,
                "outflows_cents": outflows,
                "net_cents": net,
                "opening_cents": opening,
                "closing_cents": closing,
                "savings_rate": savings_rate,
            }
        )

    # cash-flow continuity check
    continuity_breaks = []
    for a, b in zip(monthly, monthly[1:]):
        if a["closing_cents"] is not None and b["opening_cents"] is not None:
            if abs(a["closing_cents"] - b["opening_cents"]) > 1:
                continuity_breaks.append(b["month"])

    # ---- totals ----
    total_income = sum(m["income_cents"] or 0 for m in monthly)
    total_expenses = sum(m["expenses_cents"] for m in monthly)
    overall_savings_rate = (
        round((total_income - total_expenses) / total_income, 4)
        if (total_income > 0 and not is_card)
        else None
    )

    # ---- categories ----
    spend = df[(df["amount_cents"] < 0) & (df["category"] != "Transfers")].copy()
    spend["spend_cents"] = -spend["amount_cents"]
    cat_totals = (
        spend.groupby("category")["spend_cents"].agg(["sum", "count"]).sort_values("sum", ascending=False)
    )
    top_categories = [
        {
            "category": category,
            "total_cents": int(row["sum"]),
            "count": int(row["count"]),
            "share": round(float(row["sum"]) / float(cat_totals["sum"].sum()), 4)
            if cat_totals["sum"].sum()
            else 0,
        }
        for category, row in cat_totals.iterrows()
    ]

    # per category per month (for MoM deltas and charts)
    by_cat_month = (
        spend.pivot_table(index="month", columns="category", values="spend_cents", aggfunc="sum", fill_value=0)
        .astype(int)
        .to_dict(orient="index")
        if not spend.empty
        else {}
    )

    # ---- largest transactions ----
    def _txn_row(row) -> dict:
        return {
            "txn_id": row["txn_id"],
            "date": row["date"].date().isoformat(),
            "description": row["description"],
            "amount_cents": int(row["amount_cents"]),
            "category": row["category"],
        }

    largest_debits = [_txn_row(r) for _, r in df.nsmallest(10, "amount_cents").iterrows() if r["amount_cents"] < 0]
    largest_credits = [_txn_row(r) for _, r in df.nlargest(10, "amount_cents").iterrows() if r["amount_cents"] > 0]

    recurring = _detect_recurring(df)
    spikes = _detect_spikes(df, months)

    return {
        "currency": meta.currency,
        "statement_type": meta.statement_type.value,
        "months": months,
        "monthly": monthly,
        "totals": {
            "income_cents": None if is_card else total_income,
            "expenses_cents": total_expenses,
            "net_cents": sum(m["net_cents"] for m in monthly),
            "savings_rate": overall_savings_rate,
            "transaction_count": len(txns),
        },
        "top_categories": top_categories,
        "by_category_month": by_cat_month,
        "largest_debits": largest_debits,
        "largest_credits": largest_credits,
        "recurring": recurring,
        "spikes": spikes,
        "cashflow_continuity_breaks": continuity_breaks,
    }
