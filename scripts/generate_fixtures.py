"""Generate deterministic synthetic statement fixtures (NO real data, ever).

Outputs into backend/tests/fixtures/:
  clean_bank_a.csv       clean layout, separate debit/credit columns, running balance
  messy_bank_b.csv       DD/MM dates, single signed amount col, European decimals,
                         2 preamble lines before the header, newest-first order
  statement_bank_c.pdf   3-page tabular PDF (reportlab) of the same account
  encrypted_bank_d.pdf   the same PDF, password-protected (password: demo1234)
  garbage.pdf            not really a PDF
  creditcard_bank_e.csv  credit-card statement (spend positive, no running balance)
  labels.csv             200 labelled (description, direction, category) rows
  ground_truth.json      planted patterns + expected numbers for assertions

Run: python scripts/generate_fixtures.py
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import random
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "backend" / "tests" / "fixtures"
PASSWORD = "demo1234"
OPENING_CENTS = 420_000  # 4,200.00

rng = random.Random(42)


def d(month: int, day: int) -> dt.date:
    return dt.date(2026, month, day)


def cents(units: float) -> int:
    return round(units * 100)


# ---------------------------------------------------------------------------
# Transaction script for the current account (Mar-May 2026)
# amount > 0 = credit (money in), amount < 0 = debit (money out)
# ---------------------------------------------------------------------------


def build_rows() -> list[dict]:
    rows: list[dict] = []

    def add(date: dt.date, desc: str, amount_cents: int, ref: str | None = None):
        rows.append({"date": date, "desc": desc, "amount": amount_cents, "ref": ref})

    for i, month in enumerate([3, 4, 5]):
        # salary: monthly, slightly jittered day + amount (tests recurring tolerance)
        add(d(month, [25, 26, 25][i]), "ACME CORP PTY SALARY PAYROLL", cents([5200.00, 5200.00, 5240.00][i]), f"PAY{i + 1:03d}")
        # rent as a transfer out (should NOT count as expenses)
        add(d(month, 1), "TRANSFER TO SAVINGS ACC 99887766", -cents(800.00), "SAV")
        # loan
        add(d(month, 3), "HOME LOAN EMI PAYMENT 00552211", -cents(1450.00))
        # subscriptions
        add(d(month, 12), "NETFLIX.COM 866-579-7172", -cents(15.99))
        add(d(month, 15), "SPOTIFY P2318BC44", -cents(11.99))
        add(d(month, 18), "ANYTIME FITNESS CLUB 0441", -cents(29.90))
        # utilities
        add(d(month, 8), "AGL ELECTRICITY BILL", -cents([182.40, 176.15, 198.30][i]))
        add(d(month, 9), "TELSTRA INTERNET BILL", -cents(89.00))
        # groceries (weekly-ish)
        for wk, day in enumerate([2, 9, 16, 23]):
            add(d(month, day), rng.choice(["WOOLWORTHS 2043 METRO", "COLES 0871 EXPRESS"]), -cents(round(rng.uniform(45, 145), 2)))
        # transport
        add(d(month, 6), "UBER *TRIP HELP.UBER.COM", -cents(round(rng.uniform(14, 38), 2)))
        add(d(month, 20), "UBER *TRIP HELP.UBER.COM", -cents(round(rng.uniform(14, 38), 2)))
        add(d(month, 11), "SHELL COLES EXPRESS FUEL", -cents(round(rng.uniform(55, 92), 2)))
        # dining baseline
        add(d(month, 7), "STARBUCKS COFFEE 4471", -cents(round(rng.uniform(6, 14), 2)))
        add(d(month, 14), "THAI PALACE RESTAURANT", -cents(round(rng.uniform(38, 74), 2)))
        # cash + fees
        add(d(month, 10), "ATM WITHDRAWAL WESTFIELD 004", -cents(200.00))
        add(d(month, 10), "ATM FEE", -cents(2.50))
        add(d(month, 28), "MONTHLY ACCOUNT FEE", -cents(5.00))

    # planted: duplicate charge (month 4) — same merchant+amount, 1 day apart
    add(d(4, 21), "CLOUDSTREAM MEDIA PASS", -cents(19.99))
    add(d(4, 22), "CLOUDSTREAM MEDIA PASS", -cents(19.99))
    # planted: reversal pair (month 4)
    add(d(4, 16), "AMAZON MKTPLACE PMTS", -cents(89.99))
    add(d(4, 18), "AMAZON MKTPLACE PMTS", cents(89.99))
    # planted: keyword failed transaction (month 5)
    add(d(5, 13), "DIRECT DEBIT DISHONOURED INSUFFICIENT FUNDS", -cents(0.00) or -1)  # placeholder replaced below
    rows[-1]["amount"] = -cents(45.00)
    # planted: dining spike in May (month 3 of statement)
    for day, amount in [(5, 128.40), (17, 96.75), (24, 152.20), (30, 88.10)]:
        add(d(5, day), "HARBOURSIDE GRILL RESTAURANT", -cents(amount))
    # planted: overdraft fee (avoidable)
    add(d(5, 14), "OVERDRAFT FEE", -cents(15.00))
    # a refund credit that is not income (other inflows)
    add(d(3, 19), "REFUND KMART ONLINE", cents(34.50))

    rows.sort(key=lambda r: r["date"])
    return rows


def with_balances(rows: list[dict]) -> tuple[list[dict], int]:
    balance = OPENING_CENTS
    out = []
    for r in rows:
        balance += r["amount"]
        out.append({**r, "balance": balance})
    return out, balance


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------


def write_clean_csv(rows: list[dict]) -> None:
    with open(FIXTURES / "clean_bank_a.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Description", "Debit", "Credit", "Balance", "Reference"])
        for r in rows:
            debit = f"{-r['amount'] / 100:.2f}" if r["amount"] < 0 else ""
            credit = f"{r['amount'] / 100:.2f}" if r["amount"] > 0 else ""
            w.writerow(
                [
                    r["date"].isoformat(),
                    r["desc"],
                    debit,
                    credit,
                    f"{r['balance'] / 100:.2f}",
                    r["ref"] or "",
                ]
            )


def write_messy_csv(rows: list[dict]) -> None:
    """DD/MM/YYYY, single signed amount (positive = credit), European decimals,
    two preamble lines, newest-first, no balance column."""
    with open(FIXTURES / "messy_bank_b.csv", "w", newline="", encoding="utf-8") as f:
        f.write("Kontoauszug Export;;;\n")
        f.write("Konto: 00 4462 9917;Zeitraum: 01/03/2026 - 31/05/2026;;\n")
        w = csv.writer(f, delimiter=";")
        w.writerow(["Buchungstag", "Verwendungszweck", "Betrag", "Referenz"])
        for r in reversed(rows):
            euro = f"{abs(r['amount']) // 100},{abs(r['amount']) % 100:02d}"
            if abs(r["amount"]) >= 100_000:
                units = abs(r["amount"]) // 100
                euro = f"{units // 1000}.{units % 1000:03d},{abs(r['amount']) % 100:02d}"
            sign = "-" if r["amount"] < 0 else ""
            w.writerow([r["date"].strftime("%d/%m/%Y"), r["desc"], f"{sign}{euro}", r["ref"] or ""])


def write_pdf(rows: list[dict], closing: int) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet

    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=18 * mm, bottomMargin=16 * mm)

    story = [
        Paragraph("<b>FIRST MERIDIAN BANK</b>", styles["Title"]),
        Paragraph("Account Statement — Everyday Transaction Account", styles["Heading3"]),
        Paragraph("Account holder: Alex Morgan", styles["Normal"]),
        Paragraph("Account number: 0044 6299 1755", styles["Normal"]),
        Paragraph("Statement period: 01 Mar 2026 to 31 May 2026", styles["Normal"]),
        Paragraph(f"Opening balance: {OPENING_CENTS / 100:,.2f} AUD", styles["Normal"]),
        Paragraph(f"Closing balance: {closing / 100:,.2f} AUD", styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    data = [["Date", "Description", "Debit", "Credit", "Balance"]]
    for r in rows:
        data.append(
            [
                r["date"].strftime("%d %b %Y"),
                r["desc"][:42],
                f"{-r['amount'] / 100:,.2f}" if r["amount"] < 0 else "",
                f"{r['amount'] / 100:,.2f}" if r["amount"] > 0 else "",
                f"{r['balance'] / 100:,.2f}",
            ]
        )
    table = Table(data, colWidths=[24 * mm, 74 * mm, 24 * mm, 24 * mm, 28 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.Color(0.96, 0.96, 0.96)]),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    (FIXTURES / "statement_bank_c.pdf").write_bytes(buf.getvalue())

    # Encrypted variant
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(buf.getvalue()))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(PASSWORD)
    enc = io.BytesIO()
    writer.write(enc)
    (FIXTURES / "encrypted_bank_d.pdf").write_bytes(enc.getvalue())


def write_garbage() -> None:
    (FIXTURES / "garbage.pdf").write_bytes(b"%PDF-1.4\n" + bytes(rng.getrandbits(8) for _ in range(2048)))


def write_creditcard_csv() -> None:
    """Card statement: positive Amount = charge (spend), payments negative. No balance."""
    rows = []
    for month in [4, 5]:
        rows.append((d(month, 2), "WOOLWORTHS 2043 METRO", 84.20))
        rows.append((d(month, 5), "NETFLIX.COM", 15.99))
        rows.append((d(month, 9), "UBER *TRIP", 22.35))
        rows.append((d(month, 12), "HARBOURSIDE GRILL RESTAURANT", 76.50))
        rows.append((d(month, 15), "PAYMENT RECEIVED - THANK YOU", -450.00))
        rows.append((d(month, 20), "INTL TXN FEE", 4.90))
    with open(FIXTURES / "creditcard_bank_e.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Transaction Date", "Details", "Amount"])
        for date, desc, amount in rows:
            w.writerow([date.strftime("%m/%d/%Y"), desc, f"{amount:.2f}"])


LABEL_POOL: list[tuple[str, str, str]] = [
    # (description, direction, category) — direction: in|out
    ("ACME CORP PTY SALARY PAYROLL", "in", "Income"),
    ("EMPLOYER DIRECT DEPOSIT", "in", "Income"),
    ("INTEREST PAID", "in", "Income"),
    ("ATO TAX REFUND", "in", "Income"),
    ("WOOLWORTHS 2043 METRO", "out", "Groceries"),
    ("COLES 0871 EXPRESS", "out", "Groceries"),
    ("ALDI STORES 442", "out", "Groceries"),
    ("TRADER JOES #551", "out", "Groceries"),
    ("TESCO STORES 8817", "out", "Groceries"),
    ("AGL ELECTRICITY BILL", "out", "Utilities"),
    ("TELSTRA INTERNET BILL", "out", "Utilities"),
    ("ORIGIN ENERGY PAYMENT", "out", "Utilities"),
    ("SYDNEY WATER BILL", "out", "Utilities"),
    ("COMCAST XFINITY", "out", "Utilities"),
    ("UBER *TRIP HELP.UBER.COM", "out", "Transport"),
    ("SHELL COLES EXPRESS FUEL", "out", "Transport"),
    ("LYFT RIDE THU 8PM", "out", "Transport"),
    ("OPAL TOPUP TRANSPORTNSW", "out", "Transport"),
    ("BP CONNECT SERVICE STATION FUEL", "out", "Transport"),
    ("QANTAS AIRWAYS BOOKING", "out", "Transport"),
    ("MCDONALDS 4471", "out", "Dining"),
    ("STARBUCKS COFFEE 4471", "out", "Dining"),
    ("THAI PALACE RESTAURANT", "out", "Dining"),
    ("UBER EATS ORDER", "out", "Dining"),
    ("DOMINOS PIZZA 7712", "out", "Dining"),
    ("HARBOURSIDE GRILL RESTAURANT", "out", "Dining"),
    ("NETFLIX.COM 866-579-7172", "out", "Subscriptions"),
    ("SPOTIFY P2318BC44", "out", "Subscriptions"),
    ("APPLE.COM/BILL", "out", "Subscriptions"),
    ("ADOBE CREATIVE CLOUD", "out", "Subscriptions"),
    ("ANYTIME FITNESS CLUB 0441", "out", "Subscriptions"),
    ("MICROSOFT 365 FAMILY", "out", "Subscriptions"),
    ("HOME LOAN EMI PAYMENT 00552211", "out", "Loan Payments"),
    ("SOFI STUDENT LOAN PMT", "out", "Loan Payments"),
    ("CAR LOAN REPAYMENT WESTPAC", "out", "Loan Payments"),
    ("MONTHLY ACCOUNT FEE", "out", "Fees"),
    ("ATM FEE", "out", "Fees"),
    ("OVERDRAFT FEE", "out", "Fees"),
    ("INTL TXN FEE", "out", "Fees"),
    ("LATE PAYMENT PENALTY", "out", "Fees"),
    ("TRANSFER TO SAVINGS ACC 99887766", "out", "Transfers"),
    ("ZELLE FROM JOHN SMITH", "in", "Transfers"),
    ("NEFT TRANSFER HDFC", "out", "Transfers"),
    ("VENMO PAYMENT", "out", "Transfers"),
    ("BPAY BILL PAYMENT 4471", "out", "Transfers"),
    ("ATM WITHDRAWAL WESTFIELD 004", "out", "Cash Withdrawals"),
    ("CASH WDL BRANCH 221", "out", "Cash Withdrawals"),
    ("CARDLESS CASH 8871", "out", "Cash Withdrawals"),
]

OBSCURE_POOL: list[tuple[str, str, str]] = [
    # Not rule-resolvable; the live LLM should get these, rules default to Others.
    ("J & K TRADING CO 4417", "out", "Others"),
    ("QUANTUM LEAP VENTURES", "out", "Others"),
    ("BLUE WREN STUDIO", "out", "Others"),
    ("PARKSIDE MOWING SERVICES", "out", "Others"),
    ("RIVERTOWN MARKETS STALL 12", "out", "Others"),
    ("HELIOS DAY SPA", "out", "Others"),
    ("NORTHSIDE VET CLINIC", "out", "Others"),
    ("GOLDEN GATE GIFTWARE", "out", "Others"),
    ("SUNRISE POTTERY CLASSES", "out", "Others"),
    ("WATTLE LANE BOOKS", "out", "Others"),
]


def write_labels() -> None:
    rows = []
    while len(rows) < 190:
        rows.append(rng.choice(LABEL_POOL))
    rows += OBSCURE_POOL
    rng.shuffle(rows)
    with open(FIXTURES / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["description", "direction", "category"])
        w.writerows(rows[:200])


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    rows, closing = with_balances(build_rows())
    write_clean_csv(rows)
    write_messy_csv(rows)
    write_pdf(rows, closing)
    write_garbage()
    write_creditcard_csv()
    write_labels()

    ground_truth = {
        "password": PASSWORD,
        "opening_cents": OPENING_CENTS,
        "closing_cents": closing,
        "transaction_count": len(rows),
        "months": ["2026-03", "2026-04", "2026-05"],
        "salary": {"merchant": "ACME CORP", "amounts_cents": [520000, 520000, 524000], "cadence": "monthly"},
        "duplicate": {"merchant": "CLOUDSTREAM MEDIA PASS", "amount_cents": -1999, "dates": ["2026-04-21", "2026-04-22"]},
        "reversal": {"merchant": "AMAZON MKTPLACE PMTS", "amount_cents": 8999, "dates": ["2026-04-16", "2026-04-18"]},
        "dishonour_date": "2026-05-13",
        "dining_spike_month": "2026-05",
        "subscriptions": ["NETFLIX", "SPOTIFY", "ANYTIME FITNESS"],
        "atm_monthly_cents": 20000,
        "account_number_last4": "1755",
    }
    (FIXTURES / "ground_truth.json").write_text(json.dumps(ground_truth, indent=2))
    print(f"fixtures written to {FIXTURES}")
    print(f"  rows={len(rows)} opening={OPENING_CENTS / 100:.2f} closing={closing / 100:.2f}")


if __name__ == "__main__":
    main()
