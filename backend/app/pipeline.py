"""Background processing pipeline: extract -> validate -> categorise -> insights.

Runs as an asyncio task per upload; progress is pushed onto the session's event
log (consumed by the SSE endpoint). File bytes are dropped the moment parsing
finishes — the "file destroyed" timestamp is a UI feature, not just hygiene.
"""

from __future__ import annotations

import datetime as dt
import logging

import anyio.to_thread

from . import flags, parsers
from .categorize import categorize_transactions
from .insights import compute_insights
from .models import ExtractionError
from .store import Session
from .validate import validate_statement

log = logging.getLogger(__name__)


async def process_statement(session: Session, filename: str, data: bytes, password: str | None) -> None:
    emit = session.push
    try:
        fmt = parsers.sniff_format(filename, data)
        await emit("received", detail=f"{filename} ({len(data) / 1024:.0f} KB)")

        if fmt == "pdf":
            result = await parsers.parse_pdf(data, password, emit)
        else:
            result = await parsers.parse_csv(data, emit)

        # Original file bytes are no longer needed — drop them and record when.
        del data
        destroyed_at = dt.datetime.now().isoformat(timespec="seconds")
        result.meta.file_destroyed_at = destroyed_at
        await emit("file_destroyed", detail=f"Original file deleted at {destroyed_at.split('T')[1]}")

        await emit("validating", detail=f"{len(result.transactions)} transactions")
        validation = await anyio.to_thread.run_sync(validate_statement, result.transactions, result.meta)

        # Advisory pdfplumber row-count cross-check (never triggers a retry on its own).
        if (
            result.plumber_row_estimate
            and result.plumber_row_estimate > 10
            and abs(result.plumber_row_estimate - len(result.transactions))
            > max(5, 0.3 * result.plumber_row_estimate)
        ):
            result.meta.warnings.append(
                f"Text-layer cross-check counted ~{result.plumber_row_estimate} candidate rows "
                f"vs {len(result.transactions)} extracted — review the table if something looks missing."
            )

        await emit(
            "validating",
            detail=(
                "Balances reconciled to the cent"
                if validation.status == "verified"
                else f"validation: {validation.status}"
            ),
        )

        await emit("categorising", detail="Applying rules + AI classification")
        await categorize_transactions(result.transactions)
        rule_hits = sum(1 for t in result.transactions if t.category_source == "rule")
        await emit(
            "categorising",
            detail=f"{rule_hits} by rules, {len(result.transactions) - rule_hits} by AI",
        )

        await emit("insights", detail="Computing analytics")
        insights = await anyio.to_thread.run_sync(compute_insights, result.transactions, result.meta)
        alerts = await anyio.to_thread.run_sync(flags.run_detectors, result.transactions, insights, result.meta)

        session.transactions = result.transactions
        session.meta = result.meta
        session.validation = validation
        session.pii = result.pii
        session.insights = insights
        session.alerts = alerts
        session.status = "ready"
        await emit(
            "done",
            detail=f"{len(result.transactions)} transactions across {len(insights['months'])} month(s)",
            counts={
                "transactions": len(result.transactions),
                "months": len(insights["months"]),
                "alerts": len(alerts),
                "pii_masked": result.pii.total,
            },
        )
    except ExtractionError as exc:
        log.warning("extraction error for session %s: %s", session.sid, exc)
        session.status = "error"
        session.error = exc.user_message
        await emit("error", detail=exc.user_message)
    except Exception:
        log.exception("pipeline failure for session %s", session.sid)
        session.status = "error"
        session.error = "Something went wrong processing this statement. Please try again."
        await emit("error", detail=session.error)


async def recompute(session: Session) -> None:
    """After a user recategorisation: re-run insights + detectors (pure pandas, fast)."""
    assert session.meta is not None
    session.insights = await anyio.to_thread.run_sync(
        compute_insights, session.transactions, session.meta
    )
    session.alerts = await anyio.to_thread.run_sync(
        flags.run_detectors, session.transactions, session.insights, session.meta
    )
    # Cached narration is stale now.
    session.summary_text = None
    session.suggestions = []
