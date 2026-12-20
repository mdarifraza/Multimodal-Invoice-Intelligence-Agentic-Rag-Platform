from app.schemas.invoice import InvoiceData
from src.router import AUTO_APPROVED, NEEDS_REVIEW, route
from src.validators import Issue, ValidationResult
from test_validators import make

OK = ValidationResult()


def scored(inv: InvoiceData, value: float) -> InvoiceData:
    inv.field_confidence = {f: value for f in inv.present_fields()}
    return inv


def test_auto_approved_only_when_valid_and_confident():
    d = route(scored(make(), 0.95), OK, 0.85)
    assert d.status == AUTO_APPROVED and d.reasons == []


def test_low_confidence_goes_to_review():
    inv = scored(make(), 0.95)
    inv.field_confidence["total"] = 0.6
    d = route(inv, OK, 0.85)
    assert d.status == NEEDS_REVIEW and any(r.startswith("low_confidence:total") for r in d.reasons)


def test_failed_validation_goes_to_review_even_with_perfect_confidence():
    bad = ValidationResult([Issue("total_mismatch", "x", ["total"])])
    assert route(scored(make(), 1.0), bad, 0.85).status == NEEDS_REVIEW


def test_missing_confidence_is_never_trusted():
    d = route(make(), OK, 0.85)             # no confidences at all
    assert d.status == NEEDS_REVIEW and any(r.startswith("no_confidence") for r in d.reasons)


def test_threshold_is_inclusive_and_configurable():
    assert route(scored(make(), 0.85), OK, 0.85).status == AUTO_APPROVED
    assert route(scored(make(), 0.85), OK, 0.9).status == NEEDS_REVIEW


def test_missing_required_field_goes_to_review():
    assert route(scored(make(vendor=None), 1.0), OK, 0.5).status == NEEDS_REVIEW
