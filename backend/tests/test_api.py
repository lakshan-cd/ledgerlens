"""API contract tests: the full product flow through the FastAPI app (mocked LLM)."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app

from .conftest import FIXTURES


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _upload(client, name: str, opt_in: bool = False, password: str | None = None) -> str:
    files = {"file": (name, (FIXTURES / name).read_bytes())}
    data = {"opt_in": str(opt_in).lower()}
    if password:
        data["password"] = password
    r = client.post("/api/statements", files=files, data=data)
    assert r.status_code == 202, r.text
    return r.json()["session_id"]


def _wait_ready(client, sid: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/statements/{sid}").json()
        if body["status"] in ("ready", "error"):
            return body
        time.sleep(0.1)
    raise TimeoutError("session never became ready")


def test_full_flow_clean_csv(client, ground_truth, record_case):
    sid = _upload(client, "clean_bank_a.csv")
    body = _wait_ready(client, sid)
    assert body["status"] == "ready", body

    assert body["transaction_count"] == ground_truth["transaction_count"]
    assert body["validation"]["status"] == "verified"
    assert body["meta"]["file_destroyed_at"]

    record_case(
        "TC-API-01",
        "CSV ingestion end-to-end",
        "clean_bank_a.csv (71 rows, running balance, 3 months)",
        f"all {ground_truth['transaction_count']} rows extracted; balances reconcile to the cent",
        f"count={body['transaction_count']} validation={body['validation']['status']}",
        body["validation"]["status"] == "verified",
    )

    # Transactions + categorisation
    tx = client.get(f"/api/statements/{sid}/transactions", params={"page_size": 500}).json()
    assert tx["total"] == ground_truth["transaction_count"]
    by_desc = {}
    for t in tx["transactions"]:
        by_desc.setdefault(t["description"], t)
    netflix = next(t for t in tx["transactions"] if "NETFLIX" in t["description"])
    assert netflix["category"] == "Subscriptions"
    assert netflix["category_source"] == "rule"

    # Insights
    ins = client.get(f"/api/statements/{sid}/insights").json()
    months = ins["insights"]["months"]
    assert months == ground_truth["months"]
    recurring_keys = [r["merchant_key"] for r in ins["insights"]["recurring"]]
    assert any("ACME" in k for k in recurring_keys), recurring_keys
    assert any("NETFLIX" in k for k in recurring_keys)

    # All planted alerts present
    alert_types = {a["type"] for a in ins["alerts"]}
    record_case(
        "TC-API-02",
        "Bonus detectors on planted patterns",
        "statement with planted duplicate, reversal, dishonour, fees, salary, ATM cash",
        "duplicate_charge, hidden_fees, failed_transaction, salary_consistency, loan_affordability all fire",
        f"alert_types={sorted(alert_types)}",
        {"duplicate_charge", "hidden_fees", "failed_transaction", "salary_consistency", "loan_affordability"}
        <= alert_types,
    )
    assert "duplicate_charge" in alert_types
    assert "hidden_fees" in alert_types
    assert "failed_transaction" in alert_types
    assert "salary_consistency" in alert_types
    assert "loan_affordability" in alert_types

    # Summary (mock LLM echoes exact facts -> must verify)
    s = client.post(f"/api/statements/{sid}/summary").json()
    assert s["summary"]
    assert s["verified"] is True
    assert s["suggestions"]

    # PII masked in transactions (planted account number in a transfer description)
    transfer = next(t for t in tx["transactions"] if "TRANSFER TO SAVINGS" in t["description"])
    assert "99887766" not in transfer["description"]

    # Chat: grounded tool loop (fake model calls search_transactions('uber'))
    events = _chat(client, sid, "How much did I spend on Uber?")
    kinds = [e["type"] for e in events]
    assert "tool_activity" in kinds
    assert "done" in kinds
    answer = "".join(e.get("text", "") for e in events if e["type"] == "text_delta")
    # Ground truth: sum of all UBER debits, computed independently here.
    uber_total = sum(t["amount_cents"] for t in tx["transactions"] if "UBER" in t["description"])
    expected = f"{abs(uber_total) // 100:,}.{abs(uber_total) % 100:02d}"
    record_case(
        "TC-API-03",
        "Ask-your-statement chatbot grounding",
        "question: 'How much did I spend on Uber?'",
        f"answer contains the pandas-computed Uber total ({expected} AUD, sign aside)",
        answer,
        expected in answer,
    )
    assert expected in answer
    done = next(e for e in events if e["type"] == "done")
    assert done["sources"], "sources panel data missing"

    # Recategorise -> insights recompute
    target = netflix["txn_id"]
    r = client.patch(f"/api/statements/{sid}/transactions/{target}", json={"category": "Others"})
    assert r.status_code == 200
    assert r.json()["transaction"]["category"] == "Others"
    assert r.json()["transaction"]["category_source"] == "user"

    # Persist denied without opt-in
    assert client.post(f"/api/statements/{sid}/persist").status_code == 403

    # Delete purges
    assert client.delete(f"/api/statements/{sid}").json()["deleted"] is True
    assert client.get(f"/api/statements/{sid}").status_code == 404
    record_case(
        "TC-API-04",
        "Privacy lifecycle",
        "persist without opt-in; then delete-my-data",
        "persist -> 403; delete -> session gone (404)",
        "403 then 404 as expected",
        True,
    )


def _chat(client, sid: str, message: str) -> list[dict]:
    events = []
    with client.stream("POST", f"/api/statements/{sid}/chat", json={"message": message}) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data:"):
                payload = line[len("data:") :].strip()
                if payload:
                    events.append(json.loads(payload))
    return events


def test_messy_csv_normalized(client, ground_truth, record_case):
    """DD/MM dates, European decimals, signed single column, preamble rows, newest-first."""
    sid = _upload(client, "messy_bank_b.csv")
    body = _wait_ready(client, sid)
    assert body["status"] == "ready", body
    assert body["transaction_count"] == ground_truth["transaction_count"]

    tx = client.get(f"/api/statements/{sid}/transactions", params={"page_size": 500}).json()
    dates = [t["date"] for t in tx["transactions"]]
    assert dates == sorted(dates), "newest-first statement was not reversed to chronological"
    salary = [t for t in tx["transactions"] if "ACME" in t["description"]]
    assert {t["amount_cents"] for t in salary} == {520000, 524000}
    record_case(
        "TC-API-05",
        "Messy CSV normalization (edge case)",
        "semicolon CSV, DD/MM/YYYY, European decimals (5.200,00), 2 preamble rows, newest-first",
        "same 71 transactions, chronological, amounts exact to the cent",
        f"count={len(tx['transactions'])} salary_amounts={sorted({t['amount_cents'] for t in salary})}",
        len(tx["transactions"]) == ground_truth["transaction_count"],
    )


def test_pdf_flow_with_canned_extraction(client, ground_truth):
    sid = _upload(client, "statement_bank_c.pdf")
    body = _wait_ready(client, sid)
    assert body["status"] == "ready", body
    assert body["meta"]["statement_type"] == "bank_account"
    assert body["meta"]["bank_name"] == "First Meridian Bank"
    # Account number masked to last 4
    assert body["meta"]["account_number"].endswith(ground_truth["account_number_last4"])
    assert "****" in body["meta"]["account_number"]
    assert body["validation"]["status"] == "verified"
    assert body["pii"]["total"] >= 1


def test_encrypted_pdf_password_gate(client, ground_truth, record_case):
    files = {"file": ("encrypted_bank_d.pdf", (FIXTURES / "encrypted_bank_d.pdf").read_bytes())}
    r = client.post("/api/statements", files=files, data={"opt_in": "false"})
    assert r.status_code == 422
    assert r.json()["detail"]["password_required"] is True

    sid = _upload(client, "encrypted_bank_d.pdf", password=ground_truth["password"])
    body = _wait_ready(client, sid)
    record_case(
        "TC-API-06",
        "Encrypted PDF upload (edge case)",
        "password-protected PDF: first without password, then with 'demo1234'",
        "422 password_required, then full successful analysis",
        f"second upload status={body['status']}",
        body["status"] == "ready",
    )
    assert body["status"] == "ready"


def test_garbage_pdf_friendly_error(client, record_case):
    sid = _upload(client, "garbage.pdf")
    body = _wait_ready(client, sid)
    record_case(
        "TC-API-07",
        "Corrupt file handling (edge case)",
        "garbage bytes with a %PDF header",
        "processing ends in a friendly error state, not a crash",
        f"status={body['status']} error={body['error']}",
        body["status"] == "error" and bool(body["error"]),
    )
    assert body["status"] == "error"
    assert body["error"]
    assert "Traceback" not in (body["error"] or "")


def test_credit_card_semantics_flow(client, record_case):
    sid = _upload(client, "creditcard_bank_e.csv")
    body = _wait_ready(client, sid)
    assert body["status"] == "ready", body
    assert body["meta"]["statement_type"] == "credit_card"
    ins = client.get(f"/api/statements/{sid}/insights").json()
    record_case(
        "TC-API-08",
        "Credit-card statement semantics",
        "card CSV where positive = spend; payments negative; no balance column",
        "statement_type=credit_card; no savings rate; validation not_verifiable (no red failure)",
        f"type={ins['insights']['statement_type']} savings={ins['insights']['totals']['savings_rate']} "
        f"validation={body['validation']['status']}",
        ins["insights"]["totals"]["savings_rate"] is None,
    )
    assert ins["insights"]["totals"]["savings_rate"] is None
    assert body["validation"]["status"] == "not_verifiable"
    # Purchases must be spend (negative canonical amounts)
    tx = client.get(f"/api/statements/{sid}/transactions", params={"page_size": 100}).json()
    woolies = next(t for t in tx["transactions"] if "WOOLWORTHS" in t["description"])
    assert woolies["amount_cents"] < 0


def test_upload_guards(client):
    r = client.post("/api/statements", files={"file": ("x.exe", b"MZ\x90\x00")}, data={})
    assert r.status_code == 415
    r = client.post("/api/statements", files={"file": ("empty.csv", b"")}, data={})
    assert r.status_code == 422


def test_sse_progress_events(client):
    sid = _upload(client, "clean_bank_a.csv")
    stages = []
    with client.stream("GET", f"/api/statements/{sid}/events") as r:
        for line in r.iter_lines():
            if line.startswith("event:"):
                stages.append(line.split(":", 1)[1].strip())
    assert "received" in stages
    assert "done" in stages
    assert "file_destroyed" in stages
