"""Persistence + the human-in-the-loop workflow. `save_approved` is the single gate to approved_records."""
from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import ApprovedRecord, AuditLog, Document, Extraction, ReviewQueue
from app.schemas.invoice import InvoiceData
from app.services.pipeline import PipelineResult, run_pipeline
from src.llm import LLMProvider
from src.router import AUTO_APPROVED, NEEDS_REVIEW
from src.validators import ValidationResult, validate_invoice

log = logging.getLogger(__name__)


class InvalidRecordError(Exception):
    def __init__(self, result: ValidationResult) -> None:
        super().__init__("record failed validation")
        self.result = result


class ReviewStateError(Exception):
    pass


def audit(db: Session, actor: str, action: str, entity: str, entity_id: int | None, **detail) -> None:  # noqa: ANN003
    db.add(AuditLog(actor=actor, action=action, entity=entity, entity_id=entity_id, detail=detail))


def _dump(inv: InvoiceData) -> dict:
    return inv.model_dump(mode="json")


def save_approved(db: Session, extraction: Extraction, inv: InvoiceData, approved_by: str,
                  settings: Settings | None = None) -> ApprovedRecord:
    """Re-validate and insert. Raises InvalidRecordError instead of ever writing an invalid record."""
    settings = settings or get_settings()
    result = validate_invoice(inv, tolerance=Decimal(str(settings.amount_tolerance)))
    if not result.passed:
        raise InvalidRecordError(result)
    if inv.invoice_date is None or inv.vendor is None or inv.invoice_number is None or inv.total is None:
        raise InvalidRecordError(result)           # unreachable when validation passed; keeps the types honest
    rec = ApprovedRecord(
        extraction_id=extraction.id, document_id=extraction.document_id, vendor=inv.vendor, invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date, invoice_month=inv.invoice_date.strftime("%Y-%m"), invoice_year=inv.invoice_date.year,
        subtotal=inv.subtotal, tax_amount=inv.tax.amount, total=inv.total, currency=inv.currency, data=_dump(inv),
        validation_passed=True, approved_by=approved_by)
    db.add(rec)
    db.flush()
    return rec


def _index(db: Session, extraction: Extraction, rec: ApprovedRecord) -> None:
    try:
        from app.services.rag_service import get_rag_service
        get_rag_service().index_record(rec, extraction.ocr_text)
    except Exception:  # noqa: BLE001  (indexing must never fail an upload/approval)
        log.exception("RAG indexing failed for extraction %s", extraction.id)


def fewshot_examples(db: Session, ocr_text: str, n: int) -> list[dict]:
    """Few-shot retrieval for extraction: verified past invoices from the same vendor become in-context examples."""
    first = next((ln.strip() for ln in ocr_text.splitlines() if len(ln.strip()) > 3), "")
    if not first:
        return []
    rows = db.scalars(select(ApprovedRecord).where(ApprovedRecord.vendor.ilike(first)).order_by(ApprovedRecord.id.desc()).limit(n)).all()
    return [{k: v for k, v in r.data.items() if k not in ("provenance", "field_confidence", "llm_confidence")} for r in rows]


def process_and_store(db: Session, content: bytes, filename: str, content_type: str, settings: Settings | None = None,
                      provider: LLMProvider | None = None, actor: str = "system") -> Document:
    settings = settings or get_settings()
    sha = hashlib.sha256(content).hexdigest()
    ext = Path(filename).suffix.lower() or ".bin"
    path = settings.upload_dir / f"{sha[:16]}{ext}"
    path.write_bytes(content)
    doc = Document(filename=filename[:255], content_type=content_type, sha256=sha, storage_path=str(path), status="processing")
    db.add(doc)
    db.flush()

    result: PipelineResult = run_pipeline(content, filename, settings, provider,
                                          lambda text: fewshot_examples(db, text, settings.fewshot_examples))
    doc.pages = len(result.pages)
    ext_row = Extraction(document_id=doc.id, data=_dump(result.invoice), validation=result.validation.to_dict(),
                         routing_reasons=result.decision.reasons, ocr_text=result.ocr_text, status=result.decision.status)
    db.add(ext_row)
    db.flush()
    audit(db, actor, "extracted", "extraction", ext_row.id, engine=result.engine, decision=result.decision.status,
          timings_ms=result.timings_ms)

    if result.decision.status == AUTO_APPROVED:
        try:
            rec = save_approved(db, ext_row, result.invoice, "auto", settings)
            doc.status = AUTO_APPROVED
            audit(db, "auto", "auto_approved", "approved_record", rec.id)
            db.commit()
            _index(db, ext_row, rec)
            return doc
        except InvalidRecordError:           # defence in depth: router and validator disagree -> human review
            ext_row.status = NEEDS_REVIEW
            ext_row.routing_reasons = [*ext_row.routing_reasons, "validation:recheck_failed"]
    db.add(ReviewQueue(extraction_id=ext_row.id, reasons=ext_row.routing_reasons, status="pending"))
    doc.status = NEEDS_REVIEW
    audit(db, "system", "queued_for_review", "extraction", ext_row.id, reasons=ext_row.routing_reasons)
    db.commit()
    return doc


def approve(db: Session, review_id: int, reviewer: str, edited: InvoiceData | None = None,
            settings: Settings | None = None) -> ApprovedRecord:
    item = db.get(ReviewQueue, review_id)
    if item is None:
        raise LookupError("review item not found")
    if item.status != "pending":
        raise ReviewStateError(f"review item already {item.status}")
    ext_row = item.extraction
    original = InvoiceData.model_validate(ext_row.data)
    inv = edited or original
    if edited is not None:
        inv.provenance = original.provenance or inv.provenance
    try:
        rec = save_approved(db, ext_row, inv, reviewer, settings)
    except InvalidRecordError as exc:
        ext_row.validation = exc.result.to_dict()          # show the reviewer what still fails
        audit(db, reviewer, "approve_blocked", "review", item.id, issues=[i.code for i in exc.result.issues])
        db.commit()
        raise
    inv.field_confidence = {f: 1.0 for f in inv.present_fields()}      # human verified
    ext_row.data = _dump(inv)
    ext_row.validation = {"passed": True, "issues": []}
    ext_row.status = "approved"
    item.status, item.reviewer, item.resolved_at = "approved", reviewer, datetime.now(UTC)
    ext_row.document.status = "approved"
    audit(db, reviewer, "approved", "review", item.id, edited=edited is not None)
    db.commit()
    _index(db, ext_row, rec)
    return rec


def reject(db: Session, review_id: int, reviewer: str, reason: str = "") -> ReviewQueue:
    item = db.get(ReviewQueue, review_id)
    if item is None:
        raise LookupError("review item not found")
    if item.status != "pending":
        raise ReviewStateError(f"review item already {item.status}")
    item.status, item.reviewer, item.reject_reason = "rejected", reviewer, reason
    item.resolved_at = datetime.now(UTC)
    item.extraction.status = "rejected"
    item.extraction.document.status = "rejected"
    audit(db, reviewer, "rejected", "review", item.id, reason=reason)
    db.commit()
    return item
