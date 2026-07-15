from app.pii import Masker


def test_account_number_masked(record_case):
    m = Masker()
    out = m.mask("TRANSFER TO SAVINGS ACC 99887766123")
    record_case(
        "TC-PII-01",
        "PII masking (account number)",
        "description containing 11-digit account number 99887766123",
        "digits masked, last 4 kept",
        out,
        "99887766" not in out and "6123" in out,
    )
    assert "99887766" not in out
    assert "ACCT-****6123" in out
    assert m.report.account_numbers == 1


def test_luhn_card_masked_as_card():
    m = Masker()
    # 4532015112830366 is Luhn-valid
    out = m.mask("PAYMENT CARD 4532015112830366 AUTH")
    assert "4532015112830366" not in out
    assert "CARD-****0366" in out
    assert m.report.card_numbers == 1
    assert m.report.account_numbers == 0


def test_luhn_invalid_16_digits_masked_as_account_not_card(record_case):
    m = Masker()
    out = m.mask("REF 4532015112830367")  # Luhn-invalid
    record_case(
        "TC-PII-02",
        "PII masking (negative case)",
        "Luhn-invalid 16-digit reference 4532...0367",
        "NOT reported as a card number (masked as generic account-like run)",
        f"cards={m.report.card_numbers} accounts={m.report.account_numbers} out={out}",
        m.report.card_numbers == 0,
    )
    assert m.report.card_numbers == 0
    assert m.report.account_numbers == 1


def test_short_reference_not_masked():
    m = Masker()
    out = m.mask("INVOICE 442071 PAYMENT")
    assert "442071" in out  # 6 digits: reference, not an account number
    assert m.report.total == 0


def test_email_and_phone_masked():
    m = Masker()
    out = m.mask("CONTACT jane.doe@example.com OR +61 400 123 456")
    assert "jane.doe@example.com" not in out
    assert "ja***@example.com" in out
    assert "+61 400 123 456" not in out
    assert m.report.emails == 1
    assert m.report.phones == 1


def test_iban_masked():
    m = Masker()
    out = m.mask("SEPA DE89370400440532013000 TRANSFER")
    assert "DE89370400440532013000" not in out
    assert "IBAN-****3000" in out


def test_holder_name_masked_everywhere():
    m = Masker()
    m.mask_holder_name("Alex Morgan")
    out = m.mask("TRANSFER FROM ALEX MORGAN SAVINGS")
    assert "ALEX MORGAN" not in out.upper() or "A*** M***" in out
    assert m.report.names >= 1


def test_amounts_never_masked():
    m = Masker()
    out = m.mask("POS PURCHASE 1,234.56 GROCERY")
    assert "1,234.56" in out
