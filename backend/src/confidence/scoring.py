"""Per-field confidence = 0.6 * LLM self-report + 0.4 * grounding (does the value exist on the page, and how
clean was the OCR there?), then penalised when a validation rule implicates the field. A value that cannot be
found on the page scores well below the review threshold by construction."""
from __future__ import annotations

from app.schemas.invoice import InvoiceData
from src.provenance import FieldMatch
from src.validators import ValidationResult

DEFAULT_LLM_CONF = 0.8
W_LLM, W_GROUND = 0.6, 0.4
VALIDATION_PENALTY = 0.6


def score_fields(inv: InvoiceData, matches: dict[str, FieldMatch], validation: ValidationResult) -> dict[str, float]:
    implicated = validation.implicated_fields
    out: dict[str, float] = {}
    for f in inv.present_fields():
        base = inv.llm_confidence.get(f, DEFAULT_LLM_CONF)
        m = matches.get(f)
        grounding = (m.score * m.ocr_conf) if m else 0.0
        c = W_LLM * base + W_GROUND * grounding
        if f in implicated:
            c *= VALIDATION_PENALTY
        out[f] = round(min(max(c, 0.0), 1.0), 4)
    return out
