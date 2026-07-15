"""Normalization: amounts to integer cents, dates to ISO, merchant keys.

Amounts are parsed with Decimal and stored as integer cents. Floats never touch
money. Date ambiguity (DD/MM vs MM/DD) is resolved by trying both conventions
and keeping the one that parses every row and yields a monotonic sequence.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

_RE_CURRENCY = re.compile(r"[€£$₹¥]|[A-Z]{3}(?=[\s\d])|\s")
_RE_CR_DR = re.compile(r"\b(CR|DR|C|D)\b\.?$", re.IGNORECASE)
_MERCHANT_NOISE = re.compile(
    r"\b(POS|EFTPOS|CARD|PURCHASE|PAYMENT|PMT|REF|TXN|TRANSACTION|AUTH|VISA|MASTERCARD|DEBIT|CREDIT)\b",
    re.IGNORECASE,
)
_MERCHANT_STRIP = re.compile(r"[\d#*/\\]+")


def parse_amount_cents(
    raw: str | int | float | None,
    *,
    decimal_separator: str = ".",
    thousands_separator: str = ",",
) -> int | None:
    """Parse a money string to signed integer cents. Returns None when unparseable/blank.

    Handles: 1,234.56 · 1.234,56 · (123.45) · -123.45 · 123.45 CR · $1,234.56 · 1 234,56
    """
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw * 100
    if isinstance(raw, float):
        # Only from JSON numbers (LLM extraction); quantize via str to dodge fp error.
        return int((Decimal(str(raw)) * 100).to_integral_value())
    s = str(raw).strip()
    if not s or s in {"-", "--", "N/A", "na", "null", "None"}:
        return None

    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    m = _RE_CR_DR.search(s)
    if m:
        token = m.group(1).upper()
        if token in {"DR", "D"}:
            negative = True
        s = s[: m.start()].strip()
    if s.startswith("-"):
        negative = True
        s = s[1:]
    if s.endswith("-"):  # trailing-minus convention
        negative = True
        s = s[:-1]
    s = _RE_CURRENCY.sub("", s).strip()
    if not s:
        return None

    # Resolve separators. If both . and , appear, the last-occurring one is decimal.
    if "." in s and "," in s:
        decimal_separator = "." if s.rfind(".") > s.rfind(",") else ","
        thousands_separator = "," if decimal_separator == "." else "."
    elif "," in s and "." not in s:
        # Lone comma: decimal if followed by exactly 2 digits and grouping doesn't fit thousands.
        head, _, tail = s.rpartition(",")
        if len(tail) == 2 and head:
            decimal_separator, thousands_separator = ",", "."
        elif len(tail) == 3 and s.count(",") >= 1 and (len(head) <= 3 or "," in head):
            decimal_separator, thousands_separator = ".", ","
        # else keep caller-provided hints (CSV ColumnMap)

    if thousands_separator:
        s = s.replace(thousands_separator, "")
    s = s.replace("'", "").replace(" ", "")
    if decimal_separator != ".":
        s = s.replace(decimal_separator, ".")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    cents = int((value * 100).to_integral_value())
    return -cents if negative else cents


def format_cents(cents: int | None, currency: str = "USD") -> str:
    if cents is None:
        return "—"
    sign = "-" if cents < 0 else ""
    units = abs(cents) // 100
    minor = abs(cents) % 100
    return f"{sign}{units:,}.{minor:02d} {currency}"


_DATE_FORMATS = [
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d/%m/%y",
    "%m/%d/%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%Y/%m/%d",
]


def _try_parse_all(values: list[str], fmt: str) -> list[dt.date] | None:
    out = []
    for v in values:
        try:
            out.append(dt.datetime.strptime(v.strip(), fmt).date())
        except (ValueError, AttributeError):
            return None
    return out


def _monotonic_score(dates: list[dt.date]) -> int:
    """Count of consecutive pairs that are non-decreasing (or non-increasing) — max of both."""
    if len(dates) < 2:
        return 1
    asc = sum(1 for a, b in zip(dates, dates[1:]) if b >= a)
    desc = sum(1 for a, b in zip(dates, dates[1:]) if b <= a)
    return max(asc, desc)


def parse_date_series(
    values: list[str],
    *,
    date_format: str | None = None,
    day_first: bool | None = None,
    period: tuple[dt.date | None, dt.date | None] = (None, None),
) -> list[dt.date]:
    """Parse a whole date column, resolving DD/MM vs MM/DD ambiguity.

    Strategy: candidate formats that parse *every* row are ranked by
    (rows within the statement period, monotonicity score); best wins.
    Raises ValueError when no candidate parses everything.
    """
    cleaned = [str(v).strip() for v in values]
    candidates: list[tuple[str, list[dt.date]]] = []

    formats = [date_format] if date_format else []
    if day_first is True:
        formats += ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"]
    elif day_first is False:
        formats += ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"]
    formats += _DATE_FORMATS

    seen = set()
    for fmt in formats:
        if not fmt or fmt in seen:
            continue
        seen.add(fmt)
        parsed = _try_parse_all(cleaned, fmt)
        if parsed:
            candidates.append((fmt, parsed))

    if not candidates:
        # Last resort: dateutil row-by-row (handles mixed formats), day_first hint honored.
        from dateutil import parser as duparser

        out = []
        for v in cleaned:
            try:
                out.append(duparser.parse(v, dayfirst=bool(day_first)).date())
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"unparseable date: {v!r}") from exc
        return out

    def rank(item: tuple[str, list[dt.date]]) -> tuple[int, int]:
        _, dates = item
        start, end = period
        in_period = sum(
            1
            for d in dates
            if (start is None or d >= start - dt.timedelta(days=5))
            and (end is None or d <= end + dt.timedelta(days=5))
        )
        return (in_period, _monotonic_score(dates))

    candidates.sort(key=rank, reverse=True)
    return candidates[0][1]


def merchant_key(description: str) -> str:
    """Stable key for grouping transactions by merchant."""
    s = description.upper()
    s = _MERCHANT_STRIP.sub(" ", s)
    s = _MERCHANT_NOISE.sub(" ", s)
    s = re.sub(r"\b\d{1,2}(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\b", " ", s)
    s = re.sub(r"[^A-Z ]", " ", s)
    # Drop 1-char residue left by stripped alphanumerics ("4X99" -> "X").
    s = " ".join(tok for tok in s.split() if len(tok) > 1)
    return s[:60]
