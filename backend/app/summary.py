"""Natural-language summary: generate-then-verify.

The server computes a compact facts dict (all deltas pre-computed in pandas).
Claude writes prose that may use ONLY those numbers. A deterministic verifier
extracts every numeral from the output and asserts it exists in the facts set
(within rounding tolerance). One named-discrepancy regeneration, then a Jinja2
template fallback — a wrong number structurally cannot reach the screen.
"""

from __future__ import annotations

import json
import logging
import re
from decimal import Decimal

from jinja2 import Template

from . import llm
from .models import StatementMeta, StatementType

log = logging.getLogger(__name__)

_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _cents_variants(cents: int) -> set[Decimal]:
    units = Decimal(cents) / 100
    return {
        units,
        units.quantize(Decimal("1")),
        units.quantize(Decimal("0.1")),
        abs(units),
        abs(units).quantize(Decimal("1")),
    }


def _pct_variants(rate: float) -> set[Decimal]:
    pct = Decimal(str(rate)) * 100
    return {pct.quantize(Decimal("1")), pct.quantize(Decimal("0.1")), pct.quantize(Decimal("0.01"))}


def build_facts(insights: dict, alerts: list[dict], meta: StatementMeta) -> dict:
    """Human-named facts for the prompt + the allowed-number set for the verifier."""
    t = insights["totals"]
    facts: dict = {
        "currency": insights["currency"],
        "period": f"{meta.period_start} to {meta.period_end}",
        "months_covered": len(insights["months"]),
        "transaction_count": t["transaction_count"],
        "total_expenses": round(t["expenses_cents"] / 100, 2),
        "net_movement": round(t["net_cents"] / 100, 2),
    }
    if t["income_cents"] is not None:
        facts["total_income"] = round(t["income_cents"] / 100, 2)
    if t["savings_rate"] is not None:
        facts["savings_rate_percent"] = round(t["savings_rate"] * 100, 1)
    if insights["top_categories"]:
        top = insights["top_categories"][0]
        facts["top_spending_category"] = top["category"]
        facts["top_category_amount"] = round(top["total_cents"] / 100, 2)
        facts["top_category_share_percent"] = round(top["share"] * 100, 1)
        if len(insights["top_categories"]) > 1:
            second = insights["top_categories"][1]
            facts["second_category"] = second["category"]
            facts["second_category_amount"] = round(second["total_cents"] / 100, 2)
    # Month-over-month expense change (last vs previous month)
    monthly = insights["monthly"]
    if len(monthly) >= 2 and monthly[-2]["expenses_cents"]:
        change = (monthly[-1]["expenses_cents"] - monthly[-2]["expenses_cents"]) / monthly[-2]["expenses_cents"]
        facts["latest_month"] = monthly[-1]["month_label"]
        facts["expense_change_percent"] = round(change * 100, 1)
    if insights["spikes"]:
        s = insights["spikes"][0]
        facts["biggest_spike_category"] = s["category"]
        facts["biggest_spike_amount"] = round(s["amount_cents"] / 100, 2)
    subs = [r for r in insights["recurring"] if r["category"] == "Subscriptions" and r["direction"] == "out"]
    if subs:
        facts["subscription_count"] = len(subs)
        facts["subscriptions_monthly_total"] = round(
            sum(r["typical_amount_cents"] for r in subs if r["cadence"] == "monthly") / 100, 2
        )
    fee_alert = next((a for a in alerts if a["type"] == "hidden_fees"), None)
    if fee_alert:
        facts["total_fees"] = round(fee_alert["data"]["total_cents"] / 100, 2)
    if meta.statement_type == StatementType.credit_card:
        facts["statement_kind"] = "credit card"
    return facts


def allowed_numbers(facts: dict) -> set[Decimal]:
    allowed: set[Decimal] = set()
    for key, value in facts.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            d = Decimal(str(value))
            allowed |= {d, d.quantize(Decimal("1")), abs(d)}
            if "percent" in key or "rate" in key:
                allowed.add(d.quantize(Decimal("0.1")))
        elif isinstance(value, str):
            # Numeric tokens inside string facts (dates in the period, month labels)
            # are quotable verbatim.
            for token in _NUM_RE.findall(value):
                allowed.add(Decimal(token.replace(",", "")))
    # Free small integers (counting words: "two months", "3 subscriptions", days, etc.)
    allowed |= {Decimal(i) for i in range(0, 13)}
    return allowed


def verify_numbers(text: str, facts: dict) -> list[str]:
    """Return the numerals in `text` that are NOT backed by facts (empty = verified)."""
    allowed = allowed_numbers(facts)
    offending = []
    for token in _NUM_RE.findall(text):
        value = Decimal(token.replace(",", ""))
        ok = any(
            abs(value - a) <= Decimal("0.51") or (a != 0 and abs(value / a - 1) <= Decimal("0.005"))
            for a in allowed
        )
        if not ok:
            offending.append(token)
    return offending


_TEMPLATE = Template(
    "Between {{ facts.period }}, you made {{ facts.transaction_count }} transactions"
    "{% if facts.total_income is defined %}, received {{ '%.2f'|format(facts.total_income) }} "
    "{{ facts.currency }} in income{% endif %} and spent "
    "{{ '%.2f'|format(facts.total_expenses) }} {{ facts.currency }}."
    "{% if facts.savings_rate_percent is defined %} That's a savings rate of "
    "{{ facts.savings_rate_percent }}%.{% endif %}"
    "{% if facts.top_spending_category is defined %} Your biggest spending category was "
    "{{ facts.top_spending_category }} at {{ '%.2f'|format(facts.top_category_amount) }} "
    "{{ facts.currency }} ({{ facts.top_category_share_percent }}% of spending).{% endif %}"
    "{% if facts.expense_change_percent is defined %} Spending in {{ facts.latest_month }} "
    "{% if facts.expense_change_percent >= 0 %}was up {{ facts.expense_change_percent }}%"
    "{% else %}was down {{ -facts.expense_change_percent }}%{% endif %} on the month before."
    "{% endif %}"
    "{% if facts.total_fees is defined %} You also paid {{ '%.2f'|format(facts.total_fees) }} "
    "{{ facts.currency }} in bank fees.{% endif %}"
)


def template_summary(facts: dict) -> str:
    return _TEMPLATE.render(facts=facts)


async def generate_summary(insights: dict, alerts: list[dict], meta: StatementMeta) -> tuple[str, bool]:
    """Return (summary_text, llm_verified). Falls back to the template on any failure."""
    facts = build_facts(insights, alerts, meta)
    facts_json = json.dumps(facts, ensure_ascii=False, indent=1)
    try:
        text = await llm.narrate_summary(facts_json)
        offending = verify_numbers(text, facts)
        if not offending:
            return text, True
        log.warning("summary verifier rejected numbers %s; regenerating once", offending)
        text = await llm.narrate_summary(
            facts_json
            + f"\n\nIMPORTANT: your previous attempt used the number(s) {offending} which are NOT "
            "in the facts above. Use only the exact numbers listed."
        )
        if not verify_numbers(text, facts):
            return text, True
    except Exception as exc:
        log.warning("summary narration unavailable: %s", exc)
    return template_summary(facts), False


async def generate_suggestions(levers: dict) -> list[str]:
    """Personalised saving suggestions, each verified against the computed levers."""
    try:
        text = await llm.narrate_suggestions(json.dumps(levers, ensure_ascii=False))
        suggestions = [s.strip() for s in text.splitlines() if s.strip()]
        verified = [s for s in suggestions if not verify_numbers(s, levers)]
        if verified:
            return verified[:5]
    except Exception as exc:
        log.warning("suggestion narration unavailable: %s", exc)
    # Deterministic fallback built from the same levers
    out = []
    c = levers.get("currency", "")
    if levers.get("subscriptions_monthly_cents"):
        out.append(
            f"Review your subscriptions — cancelling unused ones could free up to "
            f"{levers['subscriptions_monthly_cents'] / 100:.2f} {c} per month."
        )
    if levers.get("fees_avoidable_cents"):
        out.append(
            f"{levers['fees_avoidable_cents'] / 100:.2f} {c} of your bank fees look avoidable "
            "(ATM, late-payment, or foreign-exchange charges)."
        )
    if levers.get("duplicate_refundable_cents"):
        out.append(
            f"Chase the flagged duplicate charges — {levers['duplicate_refundable_cents'] / 100:.2f} {c} "
            "may be refundable."
        )
    if levers.get("dining_spike_delta_cents"):
        out.append(
            f"Your highest dining month was {levers['dining_spike_delta_cents'] / 100:.2f} {c} above "
            "your usual — planning meals ahead in peak months would close that gap."
        )
    return out[:5] or ["Your spending looks steady — keep it up."]
