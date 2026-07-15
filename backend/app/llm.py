"""All Claude API access, isolated behind module-level functions.

Tests monkeypatch these functions; nothing else in the app imports `anthropic`.

API constraints honored here (claude-opus-4-8):
- no sampling parameters (temperature/top_p are rejected by the model),
- no assistant prefills — format forcing is done via output_config json_schema,
- PDFs are sent as base64 document blocks,
- stop_reason == "max_tokens" is surfaced as OutputTruncated so callers can
  split the chunk instead of misdiagnosing truncation as failure.
"""

from __future__ import annotations

import base64
import json
import logging

import anthropic

from . import config

log = logging.getLogger(__name__)

_client: anthropic.AsyncAnthropic | None = None


class OutputTruncated(Exception):
    """Structured output hit max_tokens — caller should split the input and retry."""


class LLMUnavailable(Exception):
    """API failed after retry and fallback; caller degrades gracefully."""


def get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic()
    return _client


async def _create(**kwargs) -> anthropic.types.Message:
    """messages.create with a single fallback-model retry on API failure."""
    client = get_client()
    try:
        return await client.messages.create(model=config.ANTHROPIC_MODEL, **kwargs)
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
        if config.FALLBACK_MODEL:
            log.warning("primary model failed (%s); retrying on %s", exc, config.FALLBACK_MODEL)
            try:
                return await client.messages.create(model=config.FALLBACK_MODEL, **kwargs)
            except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc2:
                raise LLMUnavailable(str(exc2)) from exc2
        raise LLMUnavailable(str(exc)) from exc


def _json_from(message: anthropic.types.Message) -> dict:
    if message.stop_reason == "max_tokens":
        raise OutputTruncated()
    text = next((b.text for b in message.content if b.type == "text"), "")
    return json.loads(text)


# ---------------------------------------------------------------------------
# Structured-output schemas
# ---------------------------------------------------------------------------

_TXN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["page", "date", "description", "debit", "credit", "balance", "reference"],
    "properties": {
        "page": {
            "type": "integer",
            "description": "1-based page number WITHIN THIS DOCUMENT where the row appears",
        },
        "date": {"type": "string", "description": "ISO YYYY-MM-DD"},
        "description": {"type": "string"},
        "debit": {"type": ["number", "null"], "description": "money out, positive number or null"},
        "credit": {"type": ["number", "null"], "description": "money in, positive number or null"},
        "balance": {"type": ["number", "null"], "description": "running balance after this row, or null"},
        "reference": {"type": ["string", "null"]},
    },
}

STATEMENT_EXTRACT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "statement_type",
        "bank_name",
        "account_holder",
        "account_number",
        "currency",
        "period_start",
        "period_end",
        "opening_balance",
        "closing_balance",
        "transactions",
    ],
    "properties": {
        "statement_type": {"type": "string", "enum": ["bank_account", "credit_card", "unknown"]},
        "bank_name": {"type": ["string", "null"]},
        "account_holder": {"type": ["string", "null"]},
        "account_number": {"type": ["string", "null"]},
        "currency": {"type": "string", "description": "ISO 4217 code, e.g. USD"},
        "period_start": {"type": ["string", "null"], "description": "ISO date"},
        "period_end": {"type": ["string", "null"], "description": "ISO date"},
        "opening_balance": {"type": ["number", "null"]},
        "closing_balance": {"type": ["number", "null"]},
        "transactions": {"type": "array", "items": _TXN_SCHEMA},
    },
}

COLUMN_MAP_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "header_row_index",
        "date_col",
        "description_col",
        "debit_col",
        "credit_col",
        "amount_col",
        "balance_col",
        "reference_col",
        "date_format",
        "day_first",
        "decimal_separator",
        "thousands_separator",
        "sign_convention",
        "currency",
        "statement_type",
    ],
    "properties": {
        "header_row_index": {"type": "integer", "description": "0-based row index of the header line"},
        "date_col": {"type": "string"},
        "description_col": {"type": "string"},
        "debit_col": {"type": ["string", "null"]},
        "credit_col": {"type": ["string", "null"]},
        "amount_col": {"type": ["string", "null"]},
        "balance_col": {"type": ["string", "null"]},
        "reference_col": {"type": ["string", "null"]},
        "date_format": {"type": ["string", "null"], "description": "Python strptime format if certain"},
        "day_first": {"type": ["boolean", "null"]},
        "decimal_separator": {"type": "string", "enum": [".", ","]},
        "thousands_separator": {"type": "string", "enum": [",", ".", " ", "'", ""]},
        "sign_convention": {
            "type": "string",
            "enum": ["positive_is_credit", "positive_is_debit", "separate_columns"],
        },
        "currency": {"type": "string"},
        "statement_type": {"type": "string", "enum": ["bank_account", "credit_card", "unknown"]},
    },
}

_CLASSIFY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["classifications"],
    "properties": {
        "classifications": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["merchant_key", "category", "confidence", "reason"],
                "properties": {
                    "merchant_key": {"type": "string"},
                    "category": {
                        "type": "string",
                        "enum": [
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
                        ],
                    },
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                },
            },
        }
    },
}


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

_EXTRACT_PROMPT = (
    "You are a precise bank-statement parser. Extract EVERY transaction row from this "
    "statement exactly as printed — do not invent, merge, or skip rows, and do not "
    "compute any values that are not printed. Dates must be ISO YYYY-MM-DD (infer the "
    "year from the statement period when a row omits it). debit = money out, credit = "
    "money in, both as positive numbers; use null when a cell is empty. balance is the "
    "printed running balance for that row, or null when the statement has none. "
    "For credit-card statements, purchases/charges are debits and payments/refunds are credits. "
    "Set statement_type accordingly."
)


async def extract_pdf_chunk(pdf_bytes: bytes, *, context_note: str = "") -> dict:
    """Extract one PDF chunk into the StatementExtract shape via native PDF input."""
    b64 = base64.standard_b64encode(pdf_bytes).decode()
    message = await _create(
        max_tokens=config.EXTRACT_MAX_TOKENS,
        output_config={"format": {"type": "json_schema", "schema": STATEMENT_EXTRACT_SCHEMA}},
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": b64,
                        },
                    },
                    {"type": "text", "text": _EXTRACT_PROMPT + ("\n" + context_note if context_note else "")},
                ],
            }
        ],
    )
    return _json_from(message)


async def extract_text_chunk(text: str, *, context_note: str = "") -> dict:
    """Fallback: extract from pdfplumber-recovered text through the same schema."""
    message = await _create(
        max_tokens=config.EXTRACT_MAX_TOKENS,
        output_config={"format": {"type": "json_schema", "schema": STATEMENT_EXTRACT_SCHEMA}},
        messages=[
            {
                "role": "user",
                "content": (
                    _EXTRACT_PROMPT
                    + ("\n" + context_note if context_note else "")
                    + "\n\nSTATEMENT TEXT (extracted from PDF):\n"
                    + text
                ),
            }
        ],
    )
    return _json_from(message)


async def map_csv_columns(sample: str) -> dict:
    """One small call: map an arbitrary CSV layout onto the canonical schema."""
    message = await _create(
        max_tokens=2000,
        output_config={"format": {"type": "json_schema", "schema": COLUMN_MAP_SCHEMA}},
        messages=[
            {
                "role": "user",
                "content": (
                    "This is the beginning of a bank-statement CSV export (header + first rows, "
                    "PII already masked). Map its columns onto the canonical transaction schema. "
                    "Column names must be copied exactly. If the file uses one signed amount "
                    "column, set amount_col and the sign_convention; if separate debit/credit "
                    "columns, set both and sign_convention=separate_columns.\n\n" + sample
                ),
            }
        ],
    )
    return _json_from(message)


async def classify_merchants(merchants: list[dict]) -> list[dict]:
    """Classify unresolved merchants (deduped) into the 11 categories in ONE call.

    merchants: [{merchant_key, sample_description, direction, typical_amount}]
    """
    message = await _create(
        max_tokens=4000,
        output_config={"format": {"type": "json_schema", "schema": _CLASSIFY_SCHEMA}},
        messages=[
            {
                "role": "user",
                "content": (
                    "Classify each bank-statement merchant into exactly one of the 11 categories. "
                    "direction 'in' means money received, 'out' means money spent. "
                    "Use 'Others' when genuinely unsure — never guess a specific category "
                    "without evidence in the description.\n\n"
                    + json.dumps(merchants, ensure_ascii=False)
                ),
            }
        ],
    )
    return _json_from(message).get("classifications", [])


# ---------------------------------------------------------------------------
# Narration
# ---------------------------------------------------------------------------


async def narrate_summary(facts_json: str) -> str:
    message = await _create(
        max_tokens=1000,
        messages=[
            {
                "role": "user",
                "content": (
                    "Write a short, plain-English summary (4-6 sentences) of this person's "
                    "bank statement for a banking app. Friendly but factual. You MUST use only "
                    "the numbers given below, verbatim (same rounding) — never compute, estimate, "
                    "or invent a figure. Mention the biggest spending drivers and any notable "
                    "change. No headers, no bullet points, no preamble.\n\nFACTS:\n" + facts_json
                ),
            }
        ],
    )
    return next((b.text for b in message.content if b.type == "text"), "").strip()


async def narrate_suggestions(levers_json: str) -> str:
    message = await _create(
        max_tokens=1200,
        messages=[
            {
                "role": "user",
                "content": (
                    "Write 3-5 personalised money-saving suggestions as a JSON array of strings "
                    "(no markdown). Each suggestion must cite only the exact numbers provided "
                    "below, verbatim — never compute or invent figures. Be specific and "
                    "actionable, not generic advice.\n\nCOMPUTED LEVERS:\n" + levers_json
                ),
            }
        ],
    )
    text = next((b.text for b in message.content if b.type == "text"), "").strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return "\n".join(str(s) for s in parsed)
    except json.JSONDecodeError:
        pass
    return text


# ---------------------------------------------------------------------------
# Chat (single API call; the tool loop lives in chat.py)
# ---------------------------------------------------------------------------


def chat_stream(*, system: list[dict], messages: list[dict], tools: list[dict]):
    """Return the SDK streaming context manager for one chat turn."""
    client = get_client()
    return client.messages.stream(
        model=config.ANTHROPIC_MODEL,
        max_tokens=2000,
        system=system,
        messages=messages,
        tools=tools,
    )
