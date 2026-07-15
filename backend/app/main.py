"""LedgerLens API: FastAPI app serving the JSON API, SSE streams, and the built SPA."""

from __future__ import annotations

import asyncio
import io
import json
import logging
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pypdf import PdfReader
from sse_starlette.sse import EventSourceResponse

from . import config, pipeline
from .categorize import recategorize
from .flags import compute_saving_levers
from .models import CATEGORIES
from .store import STORE, Session, persist_session
from .summary import generate_suggestions, generate_summary

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

app = FastAPI(title="LedgerLens", docs_url=None, redoc_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],  # Vite dev server
    allow_methods=["*"],
    allow_headers=["*"],
)


def _session_or_404(sid: str) -> Session:
    session = STORE.get(sid)
    if session is None:
        raise HTTPException(404, "session not found or expired")
    return session


def _ready_or_409(session: Session) -> Session:
    if session.status == "error":
        raise HTTPException(409, session.error or "processing failed")
    if session.status != "ready":
        raise HTTPException(409, "statement is still processing")
    return session


# ---------------------------------------------------------------------------
# Upload & lifecycle
# ---------------------------------------------------------------------------


@app.post("/api/statements", status_code=202)
async def upload_statement(
    file: UploadFile,
    opt_in: bool = Form(False),
    password: str | None = Form(None),
):
    data = await file.read()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "file exceeds the 20 MB limit")
    if not data:
        raise HTTPException(422, "empty file")
    filename = file.filename or "statement"
    if not (data[:5] == b"%PDF-" or filename.lower().endswith((".csv", ".txt", ".pdf"))):
        raise HTTPException(415, "unsupported file type — upload a PDF or CSV statement")

    # Encrypted-PDF gate: fail fast with password_required so the UI can prompt,
    # instead of discovering the lock mid-pipeline.
    if data[:5] == b"%PDF-":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(password or ""):
                return _password_required()
        except HTTPException:
            raise
        except Exception:
            pass  # unreadable header etc. — let the pipeline produce the friendly error

    session = STORE.create()
    session.opt_in = opt_in
    asyncio.create_task(pipeline.process_statement(session, filename, data, password))
    return {"session_id": session.sid}


def _password_required():
    raise HTTPException(
        status_code=422,
        detail={"password_required": True, "message": "This PDF is password-protected."},
    )


@app.get("/api/statements/{sid}/events")
async def statement_events(sid: str):
    session = _session_or_404(sid)

    async def gen():
        async for event in session.stream_events():
            yield {"event": event.get("stage", "progress"), "data": json.dumps(event)}

    return EventSourceResponse(gen(), ping=10)


@app.get("/api/statements/{sid}")
async def statement_meta(sid: str):
    session = _session_or_404(sid)
    return {
        "session_id": session.sid,
        "status": session.status,
        "error": session.error,
        "meta": session.meta.model_dump(mode="json") if session.meta else None,
        "validation": session.validation.model_dump(mode="json") if session.validation else None,
        "pii": (
            {**session.pii.model_dump(mode="json"), "total": session.pii.total} if session.pii else None
        ),
        "opt_in": session.opt_in,
        "categories": CATEGORIES,
        "transaction_count": len(session.transactions),
    }


@app.delete("/api/statements/{sid}")
async def delete_statement(sid: str):
    if not STORE.delete(sid):
        raise HTTPException(404, "session not found")
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


@app.get("/api/statements/{sid}/transactions")
async def list_transactions(
    sid: str,
    q: str = "",
    category: str = "",
    page: int = 1,
    page_size: int = 50,
):
    session = _ready_or_409(_session_or_404(sid))
    txns = session.transactions
    if q:
        needle = q.lower()
        txns = [t for t in txns if needle in t.description.lower() or needle in t.merchant_key.lower()]
    if category:
        txns = [t for t in txns if t.category == category]
    total = len(txns)
    start = max(0, (page - 1) * page_size)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "transactions": [t.model_dump(mode="json") for t in txns[start : start + page_size]],
    }


class RecategorizeBody(BaseModel):
    category: str


@app.patch("/api/statements/{sid}/transactions/{txn_id}")
async def patch_transaction(sid: str, txn_id: str, body: RecategorizeBody):
    session = _ready_or_409(_session_or_404(sid))
    txn = session.txn(txn_id)
    if txn is None:
        raise HTTPException(404, "transaction not found")
    try:
        recategorize(txn, body.category)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await pipeline.recompute(session)
    return {"transaction": txn.model_dump(mode="json"), "insights": session.insights, "alerts": session.alerts}


@app.get("/api/statements/{sid}/insights")
async def get_insights(sid: str):
    session = _ready_or_409(_session_or_404(sid))
    return {"insights": session.insights, "alerts": session.alerts}


@app.post("/api/statements/{sid}/summary")
async def post_summary(sid: str):
    session = _ready_or_409(_session_or_404(sid))
    if session.summary_text is None:
        session.summary_text, session.summary_verified = await generate_summary(
            session.insights, session.alerts, session.meta
        )
        levers = compute_saving_levers(session.insights, session.alerts, session.meta.currency)
        session.suggestions = await generate_suggestions(levers)
    return {
        "summary": session.summary_text,
        "verified": session.summary_verified,
        "suggestions": session.suggestions,
    }


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


class ChatBody(BaseModel):
    message: str


@app.post("/api/statements/{sid}/chat")
async def post_chat(sid: str, body: ChatBody):
    from .chat import chat_turn

    session = _ready_or_409(_session_or_404(sid))
    if not body.message.strip():
        raise HTTPException(422, "empty message")

    async def gen():
        async for event in chat_turn(session, body.message.strip()):
            yield {"event": event.get("type", "message"), "data": json.dumps(event)}

    return EventSourceResponse(gen(), ping=10)


# ---------------------------------------------------------------------------
# Persistence (opt-in)
# ---------------------------------------------------------------------------


@app.post("/api/statements/{sid}/persist")
async def post_persist(sid: str):
    session = _ready_or_409(_session_or_404(sid))
    if not session.opt_in:
        raise HTTPException(403, "storage was not opted into for this session")
    try:
        saved_at = persist_session(session)
    except RuntimeError as exc:
        raise HTTPException(501, str(exc)) from exc
    return {"persisted": True, "saved_at": saved_at, "note": "masked data only, encrypted at rest"}


# ---------------------------------------------------------------------------
# Health + SPA
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def health():
    return {"status": "ok", "model": config.ANTHROPIC_MODEL}


_STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
if _STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=_STATIC_DIR / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        candidate = _STATIC_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_STATIC_DIR / "index.html")
