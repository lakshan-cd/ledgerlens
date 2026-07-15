import datetime as dt

from app.models import StatementMeta, StatementType
from app.validate import validate_statement

from .conftest import make_txn


def _meta(opening: int, closing: int, st=StatementType.bank_account) -> StatementMeta:
    return StatementMeta(
        statement_type=st,
        currency="AUD",
        period_start=dt.date(2026, 4, 1),
        period_end=dt.date(2026, 4, 30),
        opening_balance_cents=opening,
        closing_balance_cents=closing,
    )


def test_reconciliation_passes(record_case):
    txns = [
        make_txn(date=dt.date(2026, 4, 2), amount_cents=-5000, balance_cents=95000),
        make_txn(date=dt.date(2026, 4, 3), amount_cents=20000, balance_cents=115000),
    ]
    report = validate_statement(txns, _meta(100000, 115000))
    record_case(
        "TC-VAL-01",
        "Balance reconciliation",
        "opening 1000.00, debit 50.00, credit 200.00, closing 1150.00",
        "status=verified, delta=0",
        f"status={report.status} delta={report.reconciliation_delta_cents}",
        report.status == "verified",
    )
    assert report.status == "verified"
    assert report.reconciliation_delta_cents == 0
    assert report.rows_balance_verified == 2


def test_sign_flip_self_heal(record_case):
    # Extraction inverted debit/credit: flipping reconciles exactly.
    txns = [
        make_txn(date=dt.date(2026, 4, 2), amount_cents=5000),
        make_txn(date=dt.date(2026, 4, 3), amount_cents=-20000),
    ]
    report = validate_statement(txns, _meta(100000, 115000))
    record_case(
        "TC-VAL-02",
        "Sign-flip self-heal",
        "debit/credit columns swapped by extraction (net -150.00 instead of +150.00)",
        "flip applied automatically; reconciliation passes",
        f"sign_flip_applied={report.sign_flip_applied} status={report.status}",
        report.sign_flip_applied and report.status == "verified",
    )
    assert report.sign_flip_applied
    assert report.status == "verified"
    assert txns[0].amount_cents == -5000  # flipped in place


def test_sign_flip_disabled_for_credit_cards():
    txns = [make_txn(amount_cents=5000), make_txn(amount_cents=-20000)]
    report = validate_statement(txns, _meta(100000, 115000, st=StatementType.credit_card))
    assert not report.sign_flip_applied
    assert report.status == "partial"


def test_row_mismatch_pinpointed(record_case):
    txns = [
        make_txn(date=dt.date(2026, 4, 2), amount_cents=-5000, balance_cents=95000),
        make_txn(date=dt.date(2026, 4, 3), amount_cents=-1000, balance_cents=93500),  # off by 5.00
        make_txn(date=dt.date(2026, 4, 4), amount_cents=2000, balance_cents=95500),
    ]
    report = validate_statement(txns, _meta(100000, 95500))
    record_case(
        "TC-VAL-03",
        "Per-row balance continuity",
        "one corrupted running-balance row among three",
        "exactly that row flagged with balance_mismatch",
        f"mismatches={report.row_mismatch_txn_ids}",
        report.row_mismatch_txn_ids == [txns[1].txn_id],
    )
    assert report.row_mismatch_txn_ids == [txns[1].txn_id]
    assert "balance_mismatch" in txns[1].flags


def test_not_verifiable_without_balances():
    txns = [make_txn(amount_cents=-5000), make_txn(amount_cents=2000)]
    meta = _meta(0, 0)
    meta.opening_balance_cents = None
    meta.closing_balance_cents = None
    report = validate_statement(txns, meta)
    assert report.status == "not_verifiable"


def test_dates_outside_period_flagged():
    txns = [make_txn(date=dt.date(2026, 6, 15), amount_cents=-5000, balance_cents=95000)]
    report = validate_statement(txns, _meta(100000, 95000))
    dates_check = next(c for c in report.checks if c.name == "dates_in_period")
    assert dates_check.status == "failed"
