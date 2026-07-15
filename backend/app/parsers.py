"""Statement ingestion: PDF (Claude native, chunked+parallel) and CSV (LLM column map).

Produces normalized, PII-masked ``Transaction`` lists plus ``StatementMeta``.
CPU-bound work (pypdf/pdfplumber/pandas) is pushed to threads by the caller.
"""

from __future__ import annotations

import asyncio
import csv as csvmod
import datetime as dt
import io
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field

import anyio.to_thread
import pandas as pd
import pdfplumber
from pypdf import PdfReader, PdfWriter

from . import config, llm
from .models import (
    ColumnMap,
    ExtractionError,
    PasswordRequired,
    PIIReport,
    StatementMeta,
    StatementType,
    Transaction,
)
from .normalize import merchant_key, parse_amount_cents, parse_date_series
from .pii import Masker

log = logging.getLogger(__name__)

_AMOUNT_LINE = re.compile(r"\d[\d,. ]*[.,]\d{2}\b")


@dataclass
class ParseResult:
    transactions: list[Transaction]
    meta: StatementMeta
    pii: PIIReport
    plumber_row_estimate: int | None = None
    warnings: list[str] = field(default_factory=list)


def sniff_format(filename: str, data: bytes) -> str:
    if data[:5] == b"%PDF-":
        return "pdf"
    if filename.lower().endswith(".pdf"):
        return "pdf"
    return "csv"


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def _open_pdf(data: bytes, password: str | None) -> tuple[bytes, int]:
    """Return (decrypted_pdf_bytes, page_count); raise PasswordRequired when locked."""
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        if not reader.decrypt(""):
            if not password or not reader.decrypt(password):
                raise PasswordRequired()
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        reader = PdfReader(io.BytesIO(data))
    return data, len(reader.pages)


def _subpdf(data: bytes, start: int, end: int) -> bytes:
    """Pages [start, end) as a standalone PDF."""
    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter()
    for i in range(start, min(end, len(reader.pages))):
        writer.add_page(reader.pages[i])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _plumber_prepass(data: bytes) -> tuple[list[str], list[int]]:
    """Per-page text + candidate transaction-row counts (advisory only)."""
    texts: list[str] = []
    row_counts: list[int] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            texts.append(text)
            row_counts.append(sum(1 for line in text.splitlines() if _AMOUNT_LINE.search(line)))
    return texts, row_counts


def _chunk_plan(page_count: int, row_counts: list[int]) -> list[tuple[int, int]]:
    """Overlapping page windows [start, end); adjacent windows share one page."""
    size = config.CHUNK_PAGES
    if row_counts and max(row_counts) > config.DENSE_ROWS_PER_PAGE:
        size = max(2, size // 2)
    chunks: list[tuple[int, int]] = []
    start = 0
    while start < page_count:
        end = min(start + size, page_count)
        chunks.append((start, end))
        if end >= page_count:
            break
        start = end - config.CHUNK_OVERLAP_PAGES
    return chunks


async def _extract_chunk(data: bytes, start: int, end: int, page_count: int) -> dict:
    """Extract one chunk with truncation-splitting and one repair retry."""
    note = (
        f"This document is pages {start + 1}-{end} of a {page_count}-page statement. "
        "Extract only rows visible here."
    )
    sub = await anyio.to_thread.run_sync(_subpdf, data, start, end)
    try:
        return await llm.extract_pdf_chunk(sub, context_note=note)
    except llm.OutputTruncated:
        if end - start <= 1:
            raise ExtractionError(f"page {start + 1} too dense to extract") from None
        mid = (start + end + 1) // 2
        left = await _extract_chunk(data, start, mid, page_count)
        right = await _extract_chunk(data, mid, end, page_count)
        # Right chunk pages are numbered within its own sub-document; re-base.
        for t in right.get("transactions", []):
            t["page"] = (t.get("page") or 1) + (mid - start)
        left["transactions"] = left.get("transactions", []) + right.get("transactions", [])
        if right.get("closing_balance") is not None:
            left["closing_balance"] = right["closing_balance"]
        return left
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        log.warning("chunk %s-%s schema failure (%s); one repair retry", start, end, exc)
        return await llm.extract_pdf_chunk(sub, context_note=note + " (previous attempt was invalid; be strict)")


def _merge_chunks(chunks: list[tuple[tuple[int, int], dict]]) -> dict:
    """Merge chunk extracts in page order; drop each later chunk's overlap-page rows."""
    merged: dict = {"transactions": []}
    votes: Counter = Counter()
    for idx, ((_start, _end), ex) in enumerate(chunks):
        votes[ex.get("statement_type") or "unknown"] += 1
        for key in ("bank_name", "account_holder", "account_number", "currency", "period_start", "period_end"):
            if merged.get(key) in (None, "", "unknown") and ex.get(key):
                merged[key] = ex[key]
        if idx == 0 and ex.get("opening_balance") is not None:
            merged["opening_balance"] = ex["opening_balance"]
        if ex.get("closing_balance") is not None:
            merged["closing_balance"] = ex["closing_balance"]
        rows = ex.get("transactions", [])
        if idx > 0:
            # This chunk's first page was already fully covered by the previous chunk.
            rows = [t for t in rows if (t.get("page") or 1) > config.CHUNK_OVERLAP_PAGES]
        merged["transactions"].extend(rows)
    merged["statement_type"] = next(
        (st for st, _ in votes.most_common() if st != "unknown"), "unknown"
    )
    return merged


async def parse_pdf(data: bytes, password: str | None, emit) -> ParseResult:
    data, page_count = await anyio.to_thread.run_sync(_open_pdf, data, password)
    warnings: list[str] = []
    if page_count > config.MAX_PDF_PAGES:
        warnings.append(
            f"Statement has {page_count} pages; only the first {config.MAX_PDF_PAGES} were processed."
        )
        page_count = config.MAX_PDF_PAGES

    await emit("extracting", detail=f"Reading {page_count} page(s)")
    try:
        page_texts, row_counts = await anyio.to_thread.run_sync(_plumber_prepass, data)
    except Exception:  # pragma: no cover - plumber crash on exotic PDFs is advisory only
        page_texts, row_counts = [], []
    plumber_estimate = sum(row_counts) if row_counts else None

    plan = _chunk_plan(page_count, row_counts)
    sem = asyncio.Semaphore(config.EXTRACT_CONCURRENCY)
    results: list[dict | None] = [None] * len(plan)
    errors: list[str] = []

    async def run(i: int, start: int, end: int) -> None:
        async with sem:
            try:
                results[i] = await _extract_chunk(data, start, end, page_count)
                done = sum(1 for r in results if r is not None)
                found = sum(len(r.get("transactions", [])) for r in results if r)
                await emit("extracting", detail=f"{found} transactions found", progress=done / len(plan))
            except Exception as exc:  # collected; partial-results mode below
                errors.append(f"pages {start + 1}-{end}: {exc}")

    await asyncio.gather(*(run(i, s, e) for i, (s, e) in enumerate(plan)))

    ok = [(plan[i], r) for i, r in enumerate(results) if r is not None]
    if not ok and page_texts and any(page_texts):
        # Second chance: recovered text through the same structured extraction.
        await emit("extracting", detail="Retrying via text extraction")
        try:
            text = "\n\n".join(
                f"--- page {i + 1} ---\n{t}" for i, t in enumerate(page_texts) if t
            )[:150_000]
            ex = await llm.extract_text_chunk(text)
            ok = [((0, page_count), ex)]
        except Exception as exc:
            raise ExtractionError(
                "We couldn't read this statement.",
                user_message=(
                    "We couldn't read this statement. It may be an image-only scan of "
                    "unusual quality — try a clearer copy or a CSV export."
                ),
            ) from exc
    if not ok:
        raise ExtractionError(
            "extraction failed on all chunks: " + "; ".join(errors),
            user_message="We couldn't read this statement. Try a clearer copy or a CSV export.",
        )
    if errors:
        warnings.append("Some pages could not be parsed: " + "; ".join(errors))

    merged = _merge_chunks(ok)
    result = _normalize_extract(merged, source_format="pdf", extraction_method="llm_native_pdf")
    result.meta.page_count = page_count
    result.meta.partial = bool(errors)
    result.warnings.extend(warnings)
    result.meta.warnings.extend(warnings)
    result.plumber_row_estimate = plumber_estimate
    return result


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def _decode(data: bytes) -> str:
    from charset_normalizer import from_bytes

    best = from_bytes(data).best()
    if best is not None:
        return str(best)
    return data.decode("utf-8", errors="replace")


def _csv_sample(text: str, n_lines: int = 14) -> str:
    lines = text.splitlines()[:n_lines]
    masker = Masker()  # throwaway; sample counts are not part of the statement report
    return "\n".join(masker.mask(line) for line in lines)


def _apply_column_map(text: str, cmap: ColumnMap) -> pd.DataFrame:
    lines = text.splitlines()
    body = "\n".join(lines[cmap.header_row_index :])
    try:
        dialect = csvmod.Sniffer().sniff(body[:4000], delimiters=",;\t|")
        sep = dialect.delimiter
    except csvmod.Error:
        sep = ","
    df = pd.read_csv(io.StringIO(body), sep=sep, dtype=str, skip_blank_lines=True)
    df.columns = [str(c).strip() for c in df.columns]
    return df


async def parse_csv(data: bytes, emit) -> ParseResult:
    text = await anyio.to_thread.run_sync(_decode, data)
    await emit("extracting", detail="Mapping columns")
    sample = _csv_sample(text)
    cmap = ColumnMap.model_validate(await llm.map_csv_columns(sample))

    df = await anyio.to_thread.run_sync(_apply_column_map, text, cmap)

    def col(name: str | None) -> pd.Series | None:
        if not name:
            return None
        if name in df.columns:
            return df[name]
        # tolerate case/space drift between the LLM's copy and the parsed header
        for c in df.columns:
            if c.strip().lower() == name.strip().lower():
                return df[c]
        return None

    date_s = col(cmap.date_col)
    desc_s = col(cmap.description_col)
    if date_s is None or desc_s is None:
        raise ExtractionError(
            f"column map did not match parsed header: {list(df.columns)}",
            user_message="We couldn't recognise this CSV layout. Check the file and try again.",
        )

    debit_s, credit_s = col(cmap.debit_col), col(cmap.credit_col)
    amount_s, balance_s, ref_s = col(cmap.amount_col), col(cmap.balance_col), col(cmap.reference_col)

    rows: list[dict] = []
    failures = 0
    for i in range(len(df)):
        raw_desc = str(desc_s.iloc[i]) if pd.notna(desc_s.iloc[i]) else ""
        raw_date = str(date_s.iloc[i]) if pd.notna(date_s.iloc[i]) else ""
        if not raw_date.strip() and not raw_desc.strip():
            continue

        def amt(series: pd.Series | None, row: int = i) -> int | None:
            if series is None or pd.isna(series.iloc[row]):
                return None
            return parse_amount_cents(
                str(series.iloc[row]),
                decimal_separator=cmap.decimal_separator,
                thousands_separator=cmap.thousands_separator,
            )

        debit, credit = amt(debit_s), amt(credit_s)
        if cmap.sign_convention != "separate_columns":
            signed = amt(amount_s)
            if signed is None:
                failures += 1
                continue
            if cmap.sign_convention == "positive_is_debit":
                signed = -signed
            debit, credit = (-signed, None) if signed < 0 else (None, signed)
        elif debit is None and credit is None:
            failures += 1
            continue
        rows.append(
            {
                "date": raw_date,
                "description": raw_desc,
                "debit": (abs(debit) / 100.0) if debit is not None else None,
                "credit": (abs(credit) / 100.0) if credit is not None else None,
                "balance": (amt(balance_s) / 100.0) if amt(balance_s) is not None else None,
                "reference": str(ref_s.iloc[i]) if ref_s is not None and pd.notna(ref_s.iloc[i]) else None,
                "page": 1,
            }
        )

    if not rows:
        raise ExtractionError(
            "no parseable rows in CSV",
            user_message="No transactions could be read from this CSV.",
        )
    warnings = []
    if failures > 0.1 * (len(rows) + failures):
        warnings.append(f"{failures} row(s) could not be parsed and were skipped.")

    extract = {
        "statement_type": cmap.statement_type.value,
        "currency": cmap.currency,
        "transactions": rows,
        "bank_name": None,
        "account_holder": None,
        "account_number": None,
        "period_start": None,
        "period_end": None,
        "opening_balance": None,
        "closing_balance": None,
    }
    result = _normalize_extract(
        extract,
        source_format="csv",
        extraction_method="csv_column_map",
        date_format=cmap.date_format,
        day_first=cmap.day_first,
    )
    result.warnings.extend(warnings)
    result.meta.warnings.extend(warnings)
    return result


# ---------------------------------------------------------------------------
# Shared normalization: raw extract -> masked Transactions + meta
# ---------------------------------------------------------------------------


def _to_cents(value) -> int | None:
    if value is None:
        return None
    return parse_amount_cents(value)


def _normalize_extract(
    extract: dict,
    *,
    source_format: str,
    extraction_method: str,
    date_format: str | None = None,
    day_first: bool | None = None,
) -> ParseResult:
    masker = Masker()
    holder_masked = masker.mask_holder_name(extract.get("account_holder"))
    account_masked = masker.mask_account_number(extract.get("account_number"))

    def _date(v) -> dt.date | None:
        if not v:
            return None
        try:
            return dt.date.fromisoformat(str(v)[:10])
        except ValueError:
            return None

    period_start, period_end = _date(extract.get("period_start")), _date(extract.get("period_end"))

    raw_txns = extract.get("transactions", [])
    if not raw_txns:
        raise ExtractionError(
            "no transactions extracted",
            user_message="No transactions were found in this statement.",
        )
    dates = parse_date_series(
        [str(t.get("date", "")) for t in raw_txns],
        date_format=date_format,
        day_first=day_first,
        period=(period_start, period_end),
    )
    # Newest-first statements: reverse into chronological order.
    if len(dates) > 1:
        desc_pairs = sum(1 for a, b in zip(dates, dates[1:]) if b < a)
        if desc_pairs > len(dates) / 2:
            raw_txns = list(reversed(raw_txns))
            dates = list(reversed(dates))

    txns: list[Transaction] = []
    for raw, date in zip(raw_txns, dates):
        raw_desc = str(raw.get("description") or "").strip()
        debit = _to_cents(raw.get("debit"))
        credit = _to_cents(raw.get("credit"))
        debit = abs(debit) if debit is not None else None
        credit = abs(credit) if credit is not None else None
        amount = (credit or 0) - (debit or 0)
        txns.append(
            Transaction(
                date=date,
                description_raw=raw_desc,
                description=masker.mask(raw_desc),
                merchant_key=merchant_key(raw_desc),
                amount_cents=amount,
                debit_cents=debit,
                credit_cents=credit,
                balance_cents=_to_cents(raw.get("balance")),
                reference=masker.mask(str(raw["reference"])) if raw.get("reference") else None,
            )
        )

    try:
        statement_type = StatementType(extract.get("statement_type") or "unknown")
    except ValueError:
        statement_type = StatementType.unknown

    meta = StatementMeta(
        statement_type=statement_type,
        bank_name=extract.get("bank_name"),
        account_holder=holder_masked,
        account_number=account_masked,
        currency=(extract.get("currency") or "USD")[:3].upper(),
        period_start=period_start or min(dates),
        period_end=period_end or max(dates),
        opening_balance_cents=_to_cents(extract.get("opening_balance")),
        closing_balance_cents=_to_cents(extract.get("closing_balance")),
        source_format=source_format,  # type: ignore[arg-type]
        extraction_method=extraction_method,
    )
    return ParseResult(transactions=txns, meta=meta, pii=masker.report)
