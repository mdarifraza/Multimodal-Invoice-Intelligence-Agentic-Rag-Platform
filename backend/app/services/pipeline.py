"""End-to-end extraction pipeline: ingest -> preprocess -> OCR -> extract -> provenance -> validate -> confidence -> route."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from app.core.config import Settings, get_settings
from app.schemas.invoice import InvoiceData
from src.confidence import score_fields
from src.extractor import extract_invoice
from src.ingestion import PageImage, load_document
from src.llm import LLMProvider, get_provider
from src.ocr import OcrWord, run_ocr, words_to_text
from src.preprocess import preprocess_pages
from src.provenance import attach_provenance, locate_fields
from src.router import RoutingDecision, route
from src.validators import ValidationResult, validate_invoice

log = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    pages: list[PageImage]
    words: list[OcrWord]
    ocr_text: str
    invoice: InvoiceData
    validation: ValidationResult
    decision: RoutingDecision
    engine: str
    timings_ms: dict[str, float] = field(default_factory=dict)


def run_pipeline(content: bytes, filename: str = "", settings: Settings | None = None, provider: LLMProvider | None = None,
                 examples_fn: Callable[[str], list[dict]] | None = None) -> PipelineResult:
    settings = settings or get_settings()
    provider = provider or get_provider(settings)
    t: dict[str, float] = {}
    tick = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal tick
        now = time.perf_counter()
        t[name] = round((now - tick) * 1000, 1)
        tick = now

    pages = preprocess_pages(load_document(content, filename, max_pages=settings.max_pages)); lap("ingest_preprocess")
    words = run_ocr(pages, settings.ocr_lang); lap("ocr")
    text = words_to_text(words)
    examples = examples_fn(text) if examples_fn and provider.name != "heuristic" else None
    invoice, engine = extract_invoice(text, [p.image for p in pages], provider, settings.llm_max_retries, examples); lap("extract")

    matches = locate_fields(invoice, words)
    attach_provenance(invoice, matches); lap("provenance")
    tol = Decimal(str(settings.amount_tolerance))
    validation = validate_invoice(invoice, tolerance=tol)
    invoice.field_confidence = score_fields(invoice, matches, validation)
    decision = route(invoice, validation, settings.confidence_threshold); lap("validate_route")
    return PipelineResult(pages, words, text, invoice, validation, decision, engine, t)
