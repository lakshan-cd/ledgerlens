"""Tier-1 categorisation rules: ordered (pattern, category, direction) triples.

Rules are data, not code — the Data Dictionary and the "Why this category?"
tooltips are generated from this table. ``direction`` constrains a rule to
debits ("out"), credits ("in"), or either (None). First match wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    pattern: str
    category: str
    direction: str | None = None  # "in" | "out" | None
    _compiled: re.Pattern | None = None

    def compiled(self) -> re.Pattern:
        return re.compile(self.pattern, re.IGNORECASE)


_RAW_RULES: list[tuple[str, str, str | None]] = [
    # --- Cash withdrawals (before Fees: "ATM FEE" must hit Fees first) ---
    (r"\bATM\s+FEE\b|\bATM\s+CHARGE\b", "Fees", "out"),
    (r"\bATM\b|\bCASH\s?(WDL|W/D|WITHDRAWAL|OUT)\b|\bCARDLESS\s+CASH\b", "Cash Withdrawals", "out"),
    # --- Fees ---
    (
        r"\b(FEE|FEES|CHARGE|CHARGES|COMMISSION|PENALTY|OVERDRAFT|NSF|LATE\s+PAYMENT|"
        r"SERVICE\s+CHG|MAINTENANCE|ANNUAL\s+CHG|AMC|SMS\s+(ALERT|CHG)|MARKUP|SURCHARGE|"
        r"INTL\s+TXN\s+FEE|MONTHLY\s+ACCOUNT)\b",
        "Fees",
        "out",
    ),
    # --- Income (credit-only) ---
    (
        r"\b(SALARY|PAYROLL|WAGES|PAY\s?RUN|DIRECT\s+DEP(OSIT)?|PENSION|CENTRELINK|"
        r"EMPLOYER|STIPEND|COMMISSION\s+PAY)\b",
        "Income",
        "in",
    ),
    (r"\b(INTEREST\s+(PAID|EARNED|CREDIT)|DIVIDEND|BONUS\s+INTEREST)\b", "Income", "in"),
    (r"\b(TAX\s+REFUND|ATO\s+REFUND|IRS\s+TREAS|HMRC)\b", "Income", "in"),
    # --- Loan payments ---
    (
        r"\b(EMI|LOAN\s+(PMT|PAYMENT|REPAY(MENT)?)|MORTGAGE|HOME\s+LOAN|CAR\s+LOAN|"
        r"STUDENT\s+LOAN|SOFI|AFTERPAY|KLARNA|ZIP\s?PAY|LENDING)\b",
        "Loan Payments",
        "out",
    ),
    # --- Subscriptions ---
    (
        r"\b(NETFLIX|SPOTIFY|YOUTUBE\s?(PREMIUM|MUSIC)?|DISNEY\+?|HULU|HBO|PRIME\s?VIDEO|"
        r"AMAZON\s+PRIME|APPLE\.?COM/BILL|APPLE\s+(MUSIC|TV|ONE)|ICLOUD|GOOGLE\s+(ONE|STORAGE)|"
        r"DROPBOX|ADOBE|CANVA|CHATGPT|OPENAI|ANTHROPIC|CLAUDE\.AI|MICROSOFT\s?365|OFFICE\s?365|"
        r"XBOX\s+GAME|PLAYSTATION\s+(PLUS|NETWORK)|NINTENDO|AUDIBLE|KINDLE\s+UNLTD|PATREON|"
        r"ONLYFANS|SUBSTACK|MEDIUM|LINKEDIN\s+PREMIUM|GYM\s+MEMBERSHIP|ANYTIME\s+FITNESS|"
        r"PLANET\s+FITNESS|CRUNCH|STRAVA|CALM|HEADSPACE|DUOLINGO|SUBSCRIPTION)\b",
        "Subscriptions",
        "out",
    ),
    # --- Transport ---
    (
        r"\b(UBER(?!\s*EATS)|LYFT|OLA|GRAB(?!\s?FOOD)|BOLT|TAXI|CABCHARGE|SHELL|BP|CALTEX|"
        r"CHEVRON|EXXON|MOBIL|AMPOL|7-?ELEVEN\s+FUEL|FUEL|PETROL|GAS\s+STATION|PARKING|"
        r"CITYLINK|E-?TOLL|LINKT|TRANSLINK|OPAL|MYKI|METRO\s+(TRAINS|TRANSIT|CARD|BUS)|TRANSIT|AMTRAK|"
        r"RAILWAY|TRAIN\s+TICKET|AIRLINES?|QANTAS|JETSTAR|DELTA\s+AIR|UNITED\s+AIR|RYANAIR|EASYJET)\b",
        "Transport",
        "out",
    ),
    # --- Groceries ---
    (
        r"\b(WOOLWORTHS|COLES|ALDI|IGA|SAFEWAY|KROGER|WALMART|TARGET(?!\s+OPTICAL)|COSTCO|"
        r"TRADER\s+JOE|WHOLE\s?FOODS|TESCO|SAINSBURY|ASDA|LIDL|MORRISONS|BIG\s?BAZAAR|DMART|"
        r"RELIANCE\s+(FRESH|SMART)|GROCER(Y|IES)|SUPERMARKET|FRESH\s+MARKET|FOODWORKS|SPAR\b)",
        "Groceries",
        "out",
    ),
    # --- Utilities ---
    (
        r"\b(ELECTRICITY|POWER\s+BILL|ENERGY(AUSTRALIA)?|AGL|ORIGIN\s+ENERGY|PG&E|CON\s?ED|"
        r"WATER\s+(BILL|CORP|UTILITY)|GAS\s+BILL|INTERNET|BROADBAND|TELSTRA|OPTUS|VODAFONE|"
        r"VERIZON|AT&T|T-?MOBILE|COMCAST|XFINITY|SPECTRUM|AIRTEL|JIO|BSNL|UTILITY|COUNCIL\s+RATES|"
        r"STRATA|BODY\s+CORP)\b",
        "Utilities",
        "out",
    ),
    # --- Dining ---
    (
        r"\b(UBER\s*EATS|DOORDASH|MENULOG|DELIVEROO|GRUBHUB|SWIGGY|ZOMATO|GRAB\s?FOOD|"
        r"MCDONALD|KFC|BURGER\s?KING|HUNGRY\s+JACK|SUBWAY|DOMINO|PIZZA\s?HUT|STARBUCKS|"
        r"GLORIA\s+JEAN|DUNKIN|CHIPOTLE|NANDO|GUZMAN|TACO\s+BELL|WENDY|FIVE\s+GUYS|"
        r"RESTAURANT|CAFE|COFFEE|BISTRO|DINER|EATERY|BAKERY|SUSHI|THAI\s|KEBAB|BAR\s?&\s?GRILL)\b",
        "Dining",
        "out",
    ),
    # --- Transfers (broad — near the end so specific merchants win first) ---
    (
        r"\b(TRANSFER|TRF|XFER|NEFT|IMPS|RTGS|UPI|ZELLE|VENMO|CASH\s?APP|PAYID|OSKO|BPAY|"
        r"WISE\s+TRANSFER|REVOLUT|REMITLY|WESTERN\s+UNION|MONEYGRAM|STANDING\s+ORDER|"
        r"AUTOSWEEP|SWEEP|TO\s+SAVINGS|FROM\s+SAVINGS|INTERNAL\s+TFR|OWN\s+ACCOUNT)\b",
        "Transfers",
        None,
    ),
    # --- Credit-card payment rows on card statements are transfers of money in ---
    (r"\b(PAYMENT\s+RECEIVED|PAYMENT\s+THANK\s?YOU|DIRECT\s+DEBIT\s+PAYMENT\s+RECEIVED)\b", "Transfers", "in"),
]

RULES: list[Rule] = [Rule(p, c, d) for p, c, d in _RAW_RULES]
_COMPILED: list[tuple[re.Pattern, Rule]] = [(r.compiled(), r) for r in RULES]


def match_rule(description: str, direction: str) -> tuple[str, str] | None:
    """Return (category, matched_pattern_snippet) for the first matching rule, or None.

    ``direction`` is "in" (credit) or "out" (debit).
    """
    for pattern, rule in _COMPILED:
        if rule.direction is not None and rule.direction != direction:
            continue
        m = pattern.search(description)
        if m:
            return rule.category, m.group(0).strip()
    return None
