"""Hybrid tiered categorisation into the 11 required categories.

Tier 1: ordered regex rules (instant, explainable, confidence 1.0).
Tier 2: unresolved rows deduped by merchant_key -> ONE Claude structured-output
        call on masked descriptions only.
Tier 3: in-process cache keyed by merchant_key.
Post:   deterministic sign-consistency guard (a debit can never be Income; a
        credit can never be Cash Withdrawals).
"""

from __future__ import annotations

import logging
import statistics
from collections import defaultdict

from . import llm
from .models import CATEGORIES, Transaction

log = logging.getLogger(__name__)

# merchant_key -> (category, confidence, reason)
_CACHE: dict[str, tuple[str, float, str]] = {}


def _apply(t: Transaction, category: str, source: str, confidence: float, reason: str) -> None:
    t.category = category if category in CATEGORIES else "Others"
    t.category_source = source  # type: ignore[assignment]
    t.confidence = confidence
    t.category_reason = reason


def _sign_guard(t: Transaction) -> None:
    if t.category == "Income" and t.amount_cents < 0:
        _apply(t, "Others", t.category_source, t.confidence, "sign guard: money-out row cannot be Income")
    elif t.category == "Cash Withdrawals" and t.amount_cents > 0:
        _apply(t, "Others", t.category_source, t.confidence, "sign guard: money-in row cannot be Cash Withdrawals")


async def categorize_transactions(txns: list[Transaction]) -> None:
    from .rules import match_rule

    unresolved: dict[str, list[Transaction]] = defaultdict(list)

    for t in txns:
        direction = "in" if t.amount_cents >= 0 else "out"
        hit = match_rule(t.description, direction) or match_rule(t.merchant_key, direction)
        if hit:
            category, snippet = hit
            _apply(t, category, "rule", 1.0, f"matched rule '{snippet}'")
        elif t.merchant_key in _CACHE:
            category, conf, reason = _CACHE[t.merchant_key]
            _apply(t, category, "llm", conf, reason)
        else:
            unresolved[t.merchant_key or t.description].append(t)

    if unresolved:
        payload = []
        for key, group in unresolved.items():
            amounts = [abs(t.amount_cents) for t in group]
            payload.append(
                {
                    "merchant_key": key,
                    "sample_description": group[0].description,
                    "direction": "in" if group[0].amount_cents >= 0 else "out",
                    "typical_amount": round(statistics.median(amounts) / 100, 2),
                    "occurrences": len(group),
                }
            )
        try:
            classifications = await llm.classify_merchants(payload)
        except Exception as exc:  # LLM down -> everything unresolved becomes Others
            log.warning("merchant classification failed: %s", exc)
            classifications = []
        by_key = {c["merchant_key"]: c for c in classifications}
        for key, group in unresolved.items():
            c = by_key.get(key)
            if c:
                category = c.get("category", "Others")
                conf = float(c.get("confidence", 0.5))
                reason = c.get("reason", "classified by AI")
                _CACHE[key] = (category, conf, reason)
                for t in group:
                    _apply(t, category, "llm", conf, reason)
            else:
                for t in group:
                    _apply(t, "Others", "none", 0.0, "no rule matched; AI classification unavailable")

    for t in txns:
        _sign_guard(t)


def recategorize(t: Transaction, category: str) -> None:
    """User override from the UI. Wins over everything; insights recompute after."""
    if category not in CATEGORIES:
        raise ValueError(f"unknown category: {category}")
    _apply(t, category, "user", 1.0, "set by you")
