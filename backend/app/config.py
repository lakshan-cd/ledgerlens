"""Environment-driven configuration. No secrets are ever hardcoded."""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load `.env` from repo root or backend/. override=True so a bad shell `set`
# cannot shadow the file (common on Windows when PowerShell syntax is used in cmd).
_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT / ".env", override=True)
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)

ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-8")
# Optional model to fall back to on API errors/overload (demo resilience switch).
FALLBACK_MODEL = os.environ.get("FALLBACK_MODEL", "")

# Comma-separated browser origins allowed to call the API (needed if FE is on another host).
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if o.strip()
]

MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", "3600"))

# Fernet key for opt-in persistence. Generated per-deploy; absent => persistence disabled.
FERNET_KEY = os.environ.get("FERNET_KEY", "")
PERSIST_PATH = os.environ.get("PERSIST_PATH", "data/persisted.db")

# Extraction tuning
EXTRACT_MAX_TOKENS = int(os.environ.get("EXTRACT_MAX_TOKENS", "16000"))
EXTRACT_CONCURRENCY = int(os.environ.get("EXTRACT_CONCURRENCY", "3"))
CHUNK_PAGES = int(os.environ.get("CHUNK_PAGES", "8"))
CHUNK_OVERLAP_PAGES = 1
MAX_PDF_PAGES = int(os.environ.get("MAX_PDF_PAGES", "40"))
# Shrink chunks when the pdfplumber pre-pass sees more candidate rows per page than this.
DENSE_ROWS_PER_PAGE = 50

CHAT_MAX_TOOL_ROUNDS = 4
CHAT_HISTORY_TURNS = 10
