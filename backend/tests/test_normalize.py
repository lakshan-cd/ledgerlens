import datetime as dt

import pytest

from app.normalize import merchant_key, parse_amount_cents, parse_date_series


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,234.56", 123456),
        ("1.234,56", 123456),
        ("(123.45)", -12345),
        ("123.45 CR", 12345),
        ("123.45 DR", -12345),
        ("-123.45", -12345),
        ("123.45-", -12345),
        ("$1,234.56", 123456),
        ("€1.234,56", 123456),
        ("1 234,56", 123456),
        ("0.99", 99),
        ("15", 1500),
        ("", None),
        ("-", None),
        ("N/A", None),
    ],
)
def test_parse_amount_cents(raw, expected, record_case):
    actual = parse_amount_cents(raw)
    record_case(
        "TC-NORM-01",
        "Amount normalization",
        f"raw amount string {raw!r}",
        f"{expected} cents",
        f"{actual} cents",
        actual == expected,
    )
    assert actual == expected


def test_float_from_llm_is_exact():
    # 19.99 as a JSON float must become exactly 1999 cents, never 1998.
    assert parse_amount_cents(19.99) == 1999
    assert parse_amount_cents(0.1) == 10


def test_date_disambiguation_day_first(record_case):
    # 01/03 .. 12/03 could be DD/MM or MM/DD; monotonicity resolves to DD/MM.
    values = ["01/03/2026", "05/03/2026", "12/03/2026", "13/03/2026", "28/03/2026"]
    dates = parse_date_series(values)
    expected = [dt.date(2026, 3, 1), dt.date(2026, 3, 5), dt.date(2026, 3, 12), dt.date(2026, 3, 13), dt.date(2026, 3, 28)]
    record_case(
        "TC-NORM-02",
        "Date disambiguation (DD/MM vs MM/DD)",
        "ambiguous dates 01/03/2026..28/03/2026 incl. day 13 and 28",
        "parsed day-first as March 2026, chronological",
        f"{[d.isoformat() for d in dates]}",
        dates == expected,
    )
    assert dates == expected


def test_date_disambiguation_month_first():
    # 03/01 .. 03/28 with day>12 rows forces MM/DD.
    values = ["03/01/2026", "03/05/2026", "03/13/2026", "03/28/2026"]
    dates = parse_date_series(values)
    assert dates == [dt.date(2026, 3, 1), dt.date(2026, 3, 5), dt.date(2026, 3, 13), dt.date(2026, 3, 28)]


def test_date_formats_various():
    assert parse_date_series(["2026-04-01"]) == [dt.date(2026, 4, 1)]
    assert parse_date_series(["01 Apr 2026"]) == [dt.date(2026, 4, 1)]
    assert parse_date_series(["Apr 01, 2026"]) == [dt.date(2026, 4, 1)]


def test_merchant_key_stability():
    a = merchant_key("UBER *TRIP 4X99 HELP.UBER.COM")
    b = merchant_key("UBER *TRIP 7Q21 HELP.UBER.COM")
    assert a == b
    assert "UBER" in a
