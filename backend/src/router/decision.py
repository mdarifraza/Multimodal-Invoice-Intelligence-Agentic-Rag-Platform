"""Auto-save vs human review. The ONLY path to auto_approved requires validation to pass AND every
extracted field to meet the confidence threshold. Everything else is queued for review."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas.invoice import REQUIRED_FIELDS, InvoiceData
from src.validators import ValidationResult

AUTO_APPROVED = "auto_approved"
NEEDS_REVIEW = "needs_review"


@dataclass
class RoutingDecision:
    status: str
    reasons: list[str] = field(default_factory=list)

    @property
    def auto(self) -> bool:
        return self.status == AUTO_APPROVED


def route(inv: InvoiceData, validation: ValidationResult, threshold: float = 0.85) -> RoutingDecision:
    reasons: list[str] = [f"validation:{i.code}" for i in validation.issues]
    for name in REQUIRED_FIELDS:
        if name not in inv.present_fields() and "validation:missing_field" not in reasons:
            reasons.append("validation:missing_field")
    for name in inv.present_fields():
        conf = inv.field_confidence.get(name)
        if conf is None:
            reasons.append(f"no_confidence:{name}")
        elif conf < threshold:
            reasons.append(f"low_confidence:{name}={conf:.2f}")
    return RoutingDecision(NEEDS_REVIEW if reasons else AUTO_APPROVED, reasons)
