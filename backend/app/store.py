"""In-memory session store. Ephemeral by default: RAM only, TTL-swept.

Opt-in persistence stores ONLY masked parsed JSON, Fernet-encrypted, in SQLite.
Raw statement files are never persisted under any setting.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .models import PIIReport, StatementMeta, Transaction, ValidationReport

log = logging.getLogger(__name__)


@dataclass
class Session:
    sid: str
    created_at: float = field(default_factory=time.time)
    status: str = "processing"  # processing | ready | error
    error: str | None = None
    transactions: list[Transaction] = field(default_factory=list)
    meta: StatementMeta | None = None
    validation: ValidationReport | None = None
    pii: PIIReport | None = None
    insights: dict | None = None
    alerts: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    summary_text: str | None = None
    summary_verified: bool = False
    chat_history: list[dict] = field(default_factory=list)
    opt_in: bool = False
    event_log: list[dict] = field(default_factory=list)
    _new_event: asyncio.Event = field(default_factory=asyncio.Event)

    def txn(self, txn_id: str) -> Transaction | None:
        return next((t for t in self.transactions if t.txn_id == txn_id), None)

    async def push(self, stage: str, **data) -> None:
        self.event_log.append({"stage": stage, "at": dt.datetime.now().isoformat(), **data})
        self._new_event.set()

    async def stream_events(self):
        """Yield events from the beginning of the log, then follow live ones."""
        idx = 0
        while True:
            while idx < len(self.event_log):
                yield self.event_log[idx]
                idx += 1
            if self.status in ("ready", "error"):
                return
            self._new_event.clear()
            try:
                await asyncio.wait_for(self._new_event.wait(), timeout=10.0)
            except TimeoutError:
                continue  # loop; sse-starlette pings keep the connection alive


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def create(self) -> Session:
        self.sweep()
        s = Session(sid=uuid.uuid4().hex[:16])
        self._sessions[s.sid] = s
        return s

    def get(self, sid: str) -> Session | None:
        self.sweep()
        return self._sessions.get(sid)

    def delete(self, sid: str) -> bool:
        return self._sessions.pop(sid, None) is not None

    def sweep(self) -> None:
        cutoff = time.time() - config.SESSION_TTL_SECONDS
        for sid in [k for k, v in self._sessions.items() if v.created_at < cutoff]:
            self._sessions.pop(sid, None)
            log.info("session %s expired (TTL)", sid)


STORE = SessionStore()


# ---------------------------------------------------------------------------
# Opt-in persistence (masked JSON only, Fernet-encrypted)
# ---------------------------------------------------------------------------


def persist_session(session: Session) -> str:
    if not config.FERNET_KEY:
        raise RuntimeError("persistence is not configured on this deployment (no FERNET_KEY)")
    from cryptography.fernet import Fernet

    payload = {
        "meta": session.meta.model_dump(mode="json") if session.meta else None,
        "transactions": [t.model_dump(mode="json") for t in session.transactions],
        "insights": session.insights,
        "saved_at": dt.datetime.now().isoformat(),
    }
    token = Fernet(config.FERNET_KEY.encode()).encrypt(json.dumps(payload).encode())

    path = Path(config.PERSIST_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS statements (sid TEXT PRIMARY KEY, blob BLOB, saved_at TEXT)")
        db.execute(
            "INSERT OR REPLACE INTO statements VALUES (?, ?, ?)",
            (session.sid, token, payload["saved_at"]),
        )
    return payload["saved_at"]
