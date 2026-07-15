"""PII detection and masking.

Masking happens once, at the normalization choke point, before any downstream
consumer (UI, logs, categorisation, summary, chat) sees a description. The raw
text survives only in ``Transaction.description_raw`` (RAM, never serialized).

Order matters: Luhn-validated card numbers are masked before generic digit
runs, so a card number is reported as a card, not an account number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import PIIReport

MASK_KEEP = 4  # keep the last N characters of a masked identifier

_RE_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")
_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# International-ish phone: +CC then 7-14 digits with optional separators.
_RE_PHONE = re.compile(r"(?<!\d)\+\d{1,3}[\s-]?\d[\d\s-]{5,12}\d(?!\d)")
# Candidate digit runs (allowing spaces/dashes between groups) for card/account
# checks. {7,18} repetitions + final digit = 8..19 total digits.
_RE_DIGIT_RUN = re.compile(r"(?<![\dA-Za-z])(?:\d[ -]?){7,18}\d(?![\dA-Za-z])")


def _luhn_valid(digits: str) -> bool:
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _mask_tail(value: str, kind: str) -> str:
    digits = re.sub(r"\D", "", value)
    tail = digits[-MASK_KEEP:] if len(digits) >= MASK_KEEP else digits
    prefix = {"card": "CARD", "account": "ACCT", "iban": "IBAN"}.get(kind, "XXXX")
    return f"{prefix}-****{tail}"


@dataclass
class Masker:
    """Stateful masker that accumulates a PII report across a whole statement."""

    account_holder: str | None = None
    known_account_numbers: list[str] = field(default_factory=list)
    report: PIIReport = field(default_factory=PIIReport)

    def mask(self, text: str | None) -> str:
        if not text:
            return ""
        out = text

        # IBANs first (letters+digits; would not match the digit-run regex anyway).
        def _iban(m: re.Match) -> str:
            self.report.ibans += 1
            return _mask_tail(m.group(0), "iban")

        out = _RE_IBAN.sub(_iban, out)

        def _email(m: re.Match) -> str:
            self.report.emails += 1
            name, _, domain = m.group(0).partition("@")
            return f"{name[:2]}***@{domain}"

        out = _RE_EMAIL.sub(_email, out)

        def _phone(m: re.Match) -> str:
            self.report.phones += 1
            digits = re.sub(r"\D", "", m.group(0))
            return f"+***{digits[-3:]}"

        out = _RE_PHONE.sub(_phone, out)

        # Digit runs: Luhn-valid 13-19 digit runs are cards; 8-18 digit runs are
        # treated as account numbers. Shorter runs (references, dates) pass through.
        def _digits(m: re.Match) -> str:
            digits = re.sub(r"\D", "", m.group(0))
            if _luhn_valid(digits):
                self.report.card_numbers += 1
                return _mask_tail(digits, "card")
            if 8 <= len(digits) <= 18:
                self.report.account_numbers += 1
                return _mask_tail(digits, "account")
            return m.group(0)

        out = _RE_DIGIT_RUN.sub(_digits, out)

        # Exact-string account holder name (case-insensitive), when known.
        if self.account_holder and len(self.account_holder) >= 4:
            pattern = re.compile(re.escape(self.account_holder), re.IGNORECASE)
            if pattern.search(out):
                self.report.names += pattern.subn("", out)[1]
                parts = self.account_holder.split()
                initials = " ".join(f"{p[0]}***" for p in parts if p)
                out = pattern.sub(initials, out)
        return out

    def mask_account_number(self, value: str | None) -> str | None:
        if not value:
            return None
        digits = re.sub(r"\D", "", value)
        if digits:
            self.report.account_numbers += 1
            return _mask_tail(digits, "account")
        # Non-numeric identifier — keep last 4 chars.
        self.report.account_numbers += 1
        return f"ACCT-****{value[-MASK_KEEP:]}"

    def mask_holder_name(self, value: str | None) -> str | None:
        if not value:
            return None
        self.account_holder = value.strip()
        self.report.names += 1
        parts = self.account_holder.split()
        return " ".join(f"{p[0]}***" for p in parts if p)
