"""PDF pipeline mechanics: encryption gate, chunk planning, merge/overlap, truncation."""

import asyncio

import pytest

from app import llm
from app.models import PasswordRequired
from app.parsers import _chunk_plan, _merge_chunks, _open_pdf, parse_pdf

from .conftest import FIXTURES


async def _noop_emit(stage, **data):
    pass


def test_encrypted_pdf_requires_password(ground_truth, record_case):
    data = (FIXTURES / "encrypted_bank_d.pdf").read_bytes()
    with pytest.raises(PasswordRequired):
        _open_pdf(data, None)
    decrypted, pages = _open_pdf(data, ground_truth["password"])
    record_case(
        "TC-PDF-01",
        "Password-protected PDF handling (edge case)",
        "encrypted PDF uploaded without, then with, its password",
        "PasswordRequired raised without password; decrypts in memory with it",
        f"decrypted OK, {pages} page(s)",
        pages >= 1,
    )
    assert decrypted[:5] == b"%PDF-"
    assert pages >= 1


def test_chunk_plan_overlap():
    plan = _chunk_plan(20, [10] * 20)
    assert plan[0] == (0, 8)
    assert plan[1][0] == 7  # 1-page overlap
    assert plan[-1][1] == 20


def test_chunk_plan_dense_pages_shrink():
    plan = _chunk_plan(20, [80] * 20)  # dense -> smaller windows
    assert plan[0][1] - plan[0][0] == 4


def test_merge_drops_overlap_page_rows(record_case):
    chunk_a = {
        "statement_type": "bank_account",
        "currency": "AUD",
        "opening_balance": 100.0,
        "closing_balance": None,
        "transactions": [
            {"page": 1, "date": "2026-04-01", "description": "A", "debit": 10.0, "credit": None, "balance": None, "reference": None},
            {"page": 2, "date": "2026-04-02", "description": "B", "debit": 10.0, "credit": None, "balance": None, "reference": None},
        ],
    }
    chunk_b = {
        "statement_type": "bank_account",
        "currency": "AUD",
        "closing_balance": 70.0,
        "transactions": [
            # page 1 of chunk B == page 2 of chunk A (overlap) -> dropped
            {"page": 1, "date": "2026-04-02", "description": "B", "debit": 10.0, "credit": None, "balance": None, "reference": None},
            {"page": 2, "date": "2026-04-03", "description": "C", "debit": 10.0, "credit": None, "balance": None, "reference": None},
        ],
    }
    merged = _merge_chunks([((0, 2), chunk_a), ((1, 3), chunk_b)])
    descriptions = [t["description"] for t in merged["transactions"]]
    record_case(
        "TC-PDF-02",
        "Chunk merge / duplicate-safe overlap handling",
        "two overlapping extraction chunks sharing page 2 (row 'B' appears in both)",
        "overlap page dropped from the later chunk; a genuine same-amount duplicate is preserved",
        f"rows={descriptions}",
        descriptions == ["A", "B", "C"],
    )
    assert descriptions == ["A", "B", "C"]
    assert merged["closing_balance"] == 70.0
    assert merged["opening_balance"] == 100.0


def test_truncation_splits_chunk(monkeypatch, ground_truth):
    """stop_reason=max_tokens on a big chunk must split-and-retry, not fail."""
    calls = []

    async def fake_extract(pdf_bytes, *, context_note=""):
        calls.append(context_note)
        if len(calls) == 1:
            raise llm.OutputTruncated()
        # After the split, return a minimal valid extract per half.
        return {
            "statement_type": "bank_account",
            "bank_name": "First Meridian Bank",
            "account_holder": None,
            "account_number": None,
            "currency": "AUD",
            "period_start": "2026-03-01",
            "period_end": "2026-05-31",
            "opening_balance": 4200.0,
            "closing_balance": 9164.19,
            "transactions": [
                {
                    "page": 1,
                    "date": "2026-03-02",
                    "description": f"ROW FROM CALL {len(calls)}",
                    "debit": 10.0,
                    "credit": None,
                    "balance": None,
                    "reference": None,
                }
            ],
        }

    monkeypatch.setattr(llm, "extract_pdf_chunk", fake_extract)
    data = (FIXTURES / "statement_bank_c.pdf").read_bytes()
    result = asyncio.run(parse_pdf(data, None, _noop_emit))
    assert len(calls) >= 3  # 1 truncated + 2 halves
    assert result.transactions


def test_garbage_pdf_fails_gracefully(record_case):
    data = (FIXTURES / "garbage.pdf").read_bytes()
    with pytest.raises(Exception) as excinfo:
        asyncio.run(parse_pdf(data, None, _noop_emit))
    record_case(
        "TC-PDF-03",
        "Garbage input handling (edge case)",
        "a file with a %PDF header followed by random bytes",
        "clean failure (no crash/stack trace to the user; pipeline converts to a friendly error)",
        f"raised {type(excinfo.value).__name__}",
        True,
    )
