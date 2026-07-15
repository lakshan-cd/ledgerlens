"""Canonical data model. All money is integer cents (minor units) — never floats."""

from __future__ import annotations

import datetime as dt
import uuid
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

CATEGORIES = [
    "Income",
    "Groceries",
    "Utilities",
    "Transport",
    "Dining",
    "Subscriptions",
    "Loan Payments",
    "Fees",
    "Transfers",
    "Cash Withdrawals",
    "Others",
]


class StatementType(str, Enum):
    bank_account = "bank_account"
    credit_card = "credit_card"
    unknown = "unknown"


class Transaction(BaseModel):
    txn_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    date: dt.date
    # Raw description lives in RAM only — excluded from every serialized payload.
    description_raw: str = Field(default="", exclude=True)
    description: str = ""  # masked; the only description any consumer sees
    merchant_key: str = ""
    amount_cents: int = 0  # signed; credit (money in) is positive
    debit_cents: int | None = None
    credit_cents: int | None = None
    balance_cents: int | None = None
    reference: str | None = None  # masked
    category: str = "Others"
    category_source: Literal["rule", "llm", "user", "none"] = "none"
    category_reason: str = ""
    confidence: float = 0.0
    flags: list[str] = Field(default_factory=list)


class StatementMeta(BaseModel):
    statement_type: StatementType = StatementType.unknown
    bank_name: str | None = None
    account_holder: str | None = None  # masked
    account_number: str | None = None  # masked (last 4)
    currency: str = "USD"
    period_start: dt.date | None = None
    period_end: dt.date | None = None
    opening_balance_cents: int | None = None
    closing_balance_cents: int | None = None
    source_format: Literal["pdf", "csv"] = "pdf"
    extraction_method: str = ""  # llm_native_pdf | llm_text_fallback | csv_column_map
    file_destroyed_at: str | None = None  # ISO timestamp; set the moment bytes are dropped
    page_count: int | None = None
    partial: bool = False  # true when only part of the statement could be parsed
    warnings: list[str] = Field(default_factory=list)


class ValidationCheck(BaseModel):
    name: str
    status: Literal["passed", "failed", "skipped"]
    detail: str = ""


class ValidationReport(BaseModel):
    # verified: reconciles to the cent; partial: some checks failed (details attached);
    # not_verifiable: statement carries no balances to check against.
    status: Literal["verified", "partial", "not_verifiable"] = "not_verifiable"
    checks: list[ValidationCheck] = Field(default_factory=list)
    reconciliation_delta_cents: int | None = None
    row_mismatch_txn_ids: list[str] = Field(default_factory=list)
    sign_flip_applied: bool = False
    rows_total: int = 0
    rows_balance_verified: int = 0


class PIIReport(BaseModel):
    account_numbers: int = 0
    card_numbers: int = 0
    ibans: int = 0
    emails: int = 0
    phones: int = 0
    names: int = 0

    @property
    def total(self) -> int:
        return (
            self.account_numbers
            + self.card_numbers
            + self.ibans
            + self.emails
            + self.phones
            + self.names
        )


class ColumnMap(BaseModel):
    """LLM-produced mapping of an arbitrary CSV layout onto the canonical schema."""

    header_row_index: int = 0
    date_col: str
    description_col: str
    debit_col: str | None = None
    credit_col: str | None = None
    amount_col: str | None = None  # single signed-amount column layouts
    balance_col: str | None = None
    reference_col: str | None = None
    date_format: str | None = None  # strptime format if confidently known
    day_first: bool | None = None
    decimal_separator: Literal[".", ","] = "."
    thousands_separator: Literal[",", ".", " ", "'", ""] = ","
    # positive_is_credit: signed amount col, + means money in
    # positive_is_debit: signed amount col, + means money out
    # separate_columns: distinct debit/credit columns
    sign_convention: Literal["positive_is_credit", "positive_is_debit", "separate_columns"] = (
        "separate_columns"
    )
    currency: str = "USD"
    statement_type: StatementType = StatementType.bank_account


class ExtractionError(Exception):
    """User-presentable extraction failure."""

    def __init__(self, message: str, *, user_message: str | None = None):
        super().__init__(message)
        self.user_message = user_message or message


class PasswordRequired(Exception):
    """PDF is encrypted and needs a user-supplied password."""
