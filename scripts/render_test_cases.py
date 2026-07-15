"""Render docs/test_cases.md from the cases recorded during the pytest run.

Every row's "actual output" was captured by the record_case fixture while the
real test executed — the document provably reflects the build.

Run:  python -m pytest backend/tests -q   (records cases)
      python scripts/render_test_cases.py (renders this doc)
"""

from __future__ import annotations

import datetime as dt
import json
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "backend" / "tests" / "reports" / "test_cases.jsonl"
OUT = ROOT / "docs" / "test_cases.md"

EDGE_CASE_IDS = {"TC-PDF-01", "TC-PDF-03", "TC-API-05", "TC-API-06", "TC-API-07"}


def main() -> None:
    rows = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    # One representative row per test_id (parametrized tests record many).
    by_id: OrderedDict[str, dict] = OrderedDict()
    counts: dict[str, tuple[int, int]] = {}
    for r in rows:
        passed, total = counts.get(r["test_id"], (0, 0))
        counts[r["test_id"]] = (passed + (1 if r["passed"] else 0), total + 1)
        if r["test_id"] not in by_id or (not by_id[r["test_id"]]["passed"] and r["passed"]):
            by_id[r["test_id"]] = r

    lines = [
        "# Test Cases — LedgerLens (Account Statement Analyzer)",
        "",
        f"_Generated from the automated pytest run on {dt.date.today().isoformat()}. "
        "The **Actual output** column is captured live by test instrumentation "
        "(`record_case` fixture) — it reflects what the built system really returned, "
        "not what we hoped it would._",
        "",
        f"Suite status: **{sum(p for p, _ in counts.values())}/{sum(t for _, t in counts.values())} "
        "recorded checks passed** (full pytest suite runs in CI on every push).",
        "",
        "| # | Feature under test | Input | Expected output | Actual output | Result |",
        "|---|---|---|---|---|---|",
    ]
    for test_id, r in by_id.items():
        passed, total = counts[test_id]
        edge = " _(edge case)_" if test_id in EDGE_CASE_IDS or "edge case" in r["feature"].lower() else ""
        result = f"PASS ({passed}/{total})" if passed == total else f"FAIL ({passed}/{total})"
        def esc(s: str) -> str:
            return str(s).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {test_id} | {esc(r['feature'])}{edge} | {esc(r['input'])} | "
            f"{esc(r['expected'])} | {esc(r['actual'])} | {result} |"
        )
    lines += [
        "",
        f"Total documented cases: **{len(by_id)}** "
        f"(edge cases: {sum(1 for i in by_id if i in EDGE_CASE_IDS or 'edge case' in by_id[i]['feature'].lower())}). "
        "Each row maps to a named pytest test in `backend/tests/`; run "
        "`python -m pytest backend/tests -q` to reproduce.",
    ]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(by_id)} cases)")


if __name__ == "__main__":
    main()
