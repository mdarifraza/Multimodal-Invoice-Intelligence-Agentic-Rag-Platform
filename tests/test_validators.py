from datetime import date
from decimal import Decimal

from app.schemas.invoice import InvoiceData
from conftest import GSTIN
from src.validators import gstin_check_char, valid_gstin, valid_tax_id, validate_invoice

TODAY = date(2026, 12, 20)


def make(**over) -> InvoiceData:
    base = dict(vendor="Acme", invoice_number="INV-1", invoice_date="2025-03-15",
                line_items=[{"description": "A", "quantity": 2, "unit_price": 500, "amount": 1000},
                            {"description": "B", "quantity": 3, "unit_price": 100, "amount": 300}],
                subtotal=1300, tax={"amount": 234, "rate": 18, "tax_id": GSTIN}, total=1534, currency="INR")
    base.update(over)
    return InvoiceData(**base)


def codes(inv: InvoiceData) -> set[str]:
    return {i.code for i in validate_invoice(inv, today=TODAY).issues}


def test_valid_invoice_passes():
    assert validate_invoice(make(), today=TODAY).passed


def test_missing_required_fields():
    assert "missing_field" in codes(make(vendor=None))
    assert "missing_field" in codes(make(line_items=[]))


def test_line_items_must_sum_to_subtotal():
    assert "subtotal_mismatch" in codes(make(subtotal=1400, total=1634))


def test_subtotal_plus_tax_must_equal_total():
    assert "total_mismatch" in codes(make(total=1600))


def test_rounding_tolerance():
    assert validate_invoice(make(total=Decimal("1534.01")), today=TODAY).passed
    assert not validate_invoice(make(total=Decimal("1534.50")), today=TODAY).passed


def test_future_and_implausible_dates():
    assert "future_date" in codes(make(invoice_date="2031-01-01"))
    assert "implausible_date" in codes(make(invoice_date="1985-01-01"))


def test_gstin_checksum_and_format():
    assert valid_gstin(GSTIN)
    assert not valid_gstin(GSTIN[:-1] + ("A" if GSTIN[-1] != "A" else "B"))     # bad checksum
    assert not valid_gstin("27AABCS1429B1")                                       # wrong length
    assert gstin_check_char(GSTIN[:14]) == GSTIN[14]
    assert "invalid_tax_id" in codes(make(tax={"amount": 234, "rate": 18, "tax_id": GSTIN[:-1] + "Q"}))


def test_generic_tax_ids_for_non_india():
    assert valid_tax_id("32-3538365") and valid_tax_id("100234567890003")
    assert not valid_tax_id("??")


def test_tax_rate_consistency_and_line_math():
    assert "tax_rate_mismatch" in codes(make(tax={"amount": 100, "rate": 18, "tax_id": GSTIN}, total=1400))
    bad_items = [{"description": "A", "quantity": 2, "unit_price": 500, "amount": 900}]
    assert "line_item_math" in codes(make(line_items=bad_items, subtotal=900, total=1134))


def test_total_must_be_positive_and_currency_iso():
    assert "non_positive_total" in codes(make(total=-5))
    assert "bad_currency" in codes(make(currency="RUPEES"))
