"""Advisory validation: reconciliation, running-balance continuity, date checks.

Every check degrades to a badge — validation never blocks the flow. The one
self-healing action is the sign-flip retry: when opening + Σamounts − closing
fails but flipping debit/credit reconciles to the cent, the flip is applied
(bank-account statements only; disabled for credit cards, where the heuristic
could "fix" a correct parse into confidently wrong numbers).
"""

from __future__ import annotations

from .models import StatementMeta, StatementType, Transaction, ValidationCheck, ValidationReport

TOLERANCE_CENTS = 1  # rounding tolerance


def _reconciliation_delta(txns: list[Transaction], opening: int, closing: int) -> int:
    return opening + sum(t.amount_cents for t in txns) - closing


def _flip(txns: list[Transaction]) -> None:
    for t in txns:
        t.debit_cents, t.credit_cents = t.credit_cents, t.debit_cents
        t.amount_cents = -t.amount_cents


def validate_statement(txns: list[Transaction], meta: StatementMeta) -> ValidationReport:
    report = ValidationReport(rows_total=len(txns))
    checks = report.checks

    opening, closing = meta.opening_balance_cents, meta.closing_balance_cents
    # Derive missing endpoint balances from row balances when available.
    if opening is None and txns and txns[0].balance_cents is not None:
        opening = txns[0].balance_cents - txns[0].amount_cents
    if closing is None and txns and txns[-1].balance_cents is not None:
        closing = txns[-1].balance_cents

    # --- Check 1: statement-level reconciliation (with sign-flip self-heal) ---
    if opening is not None and closing is not None:
        delta = _reconciliation_delta(txns, opening, closing)
        if abs(delta) > TOLERANCE_CENTS and meta.statement_type != StatementType.credit_card:
            flipped_delta = opening - sum(t.amount_cents for t in txns) - closing
            if abs(flipped_delta) <= TOLERANCE_CENTS:
                _flip(txns)
                report.sign_flip_applied = True
                delta = flipped_delta
        report.reconciliation_delta_cents = delta
        checks.append(
            ValidationCheck(
                name="reconciliation",
                status="passed" if abs(delta) <= TOLERANCE_CENTS else "failed",
                detail=(
                    "opening + credits − debits equals closing balance to the cent"
                    if abs(delta) <= TOLERANCE_CENTS
                    else f"off by {delta / 100:.2f}"
                ),
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="reconciliation",
                status="skipped",
                detail="statement carries no opening/closing balances to check against",
            )
        )

    # --- Check 2: per-row running-balance continuity ---
    prev_balance: int | None = opening
    verified = 0
    pending_amount = 0  # amounts accumulated across rows with null balances
    for t in txns:
        pending_amount += t.amount_cents
        if t.balance_cents is None:
            continue
        if prev_balance is not None:
            if abs(prev_balance + pending_amount - t.balance_cents) <= TOLERANCE_CENTS:
                verified += 1
            else:
                report.row_mismatch_txn_ids.append(t.txn_id)
                t.flags.append("balance_mismatch")
        prev_balance = t.balance_cents
        pending_amount = 0
    report.rows_balance_verified = verified
    rows_with_balance = sum(1 for t in txns if t.balance_cents is not None)
    if rows_with_balance:
        checks.append(
            ValidationCheck(
                name="running_balance",
                status="passed" if not report.row_mismatch_txn_ids else "failed",
                detail=(
                    f"{verified}/{rows_with_balance} rows verified against the running balance"
                    + (
                        f"; {len(report.row_mismatch_txn_ids)} mismatch(es) flagged inline"
                        if report.row_mismatch_txn_ids
                        else ""
                    )
                ),
            )
        )
    else:
        checks.append(
            ValidationCheck(name="running_balance", status="skipped", detail="no running balance column")
        )

    # --- Check 3: dates within period, chronological ---
    if meta.period_start and meta.period_end:
        outside = sum(1 for t in txns if not (meta.period_start <= t.date <= meta.period_end))
        checks.append(
            ValidationCheck(
                name="dates_in_period",
                status="passed" if outside == 0 else "failed",
                detail="" if outside == 0 else f"{outside} row(s) dated outside the statement period",
            )
        )

    # --- Overall status ---
    hard = [c for c in checks if c.name in ("reconciliation", "running_balance")]
    if all(c.status == "skipped" for c in hard):
        report.status = "not_verifiable"
    elif any(c.status == "failed" for c in checks):
        report.status = "partial"
    else:
        report.status = "verified"
    return report
