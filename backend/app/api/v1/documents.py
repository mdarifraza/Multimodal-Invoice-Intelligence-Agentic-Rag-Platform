from __future__ import annotations

import io
import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import protected
from app.core.config import get_settings
from app.core.metrics import DOCS_PROCESSED
from app.db.models import Document, Extraction
from app.db.session import get_db, session_factory
from app.schemas.document import DocumentDetail, DocumentOut, ExtractionOut, ExtractPreview
from app.services.pipeline import run_pipeline
from app.services.review_service import process_and_store
from src.ingestion import ALLOWED_EXT, IngestionError, load_document, sniff_kind
from src.preprocess import preprocess_pages

log = logging.getLogger(__name__)
router = APIRouter(dependencies=protected)


async def _read_validated(file: UploadFile) -> bytes:
    s = get_settings()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(415, f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXT)}")
    content = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {s.max_upload_mb} MB")
    if sniff_kind(content) == "unknown":
        raise HTTPException(415, "File content is not a valid PDF or image")
    return content


def _extraction_out(row: Extraction) -> ExtractionOut:
    return ExtractionOut.model_validate(row)


def _bg(content: bytes, filename: str, ctype: str) -> None:
    db = session_factory()()
    try:
        doc = process_and_store(db, content, filename, ctype)
        DOCS_PROCESSED.labels(doc.status).inc()
    except Exception:  # noqa: BLE001
        log.exception("background processing failed for %s", filename)
        DOCS_PROCESSED.labels("failed").inc()
    finally:
        db.close()


@router.post("/documents", response_model=DocumentDetail, status_code=201)
async def upload_document(background: BackgroundTasks, file: UploadFile = File(...), async_mode: bool = False,
                          db: Session = Depends(get_db)) -> DocumentDetail | Response:
    content = await _read_validated(file)
    ctype = file.content_type or "application/octet-stream"
    if async_mode:
        background.add_task(_bg, content, file.filename or "upload", ctype)
        return Response(status_code=202, content='{"status":"processing"}', media_type="application/json")
    try:
        doc = process_and_store(db, content, file.filename or "upload", ctype)
    except IngestionError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    DOCS_PROCESSED.labels(doc.status).inc()
    row = db.scalars(select(Extraction).where(Extraction.document_id == doc.id).order_by(Extraction.id.desc())).first()
    return DocumentDetail(**DocumentOut.model_validate(doc).model_dump(), extraction=_extraction_out(row) if row else None)


@router.post("/extract", response_model=ExtractPreview)
async def extract_preview(file: UploadFile = File(...)) -> ExtractPreview:
    """Stateless: run the full pipeline and return the result without saving anything."""
    content = await _read_validated(file)
    try:
        res = run_pipeline(content, file.filename or "upload")
    except IngestionError as exc:
        raise HTTPException(422, str(exc)) from exc
    return ExtractPreview(data=res.invoice, validation=res.validation.to_dict(), decision=res.decision.status, reasons=res.decision.reasons)


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(status: str | None = None, limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    q = select(Document).order_by(Document.id.desc()).limit(min(limit, 500)).offset(offset)
    if status:
        q = q.where(Document.status == status)
    return db.scalars(q).all()


@router.get("/documents/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: int, db: Session = Depends(get_db)) -> DocumentDetail:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    row = db.scalars(select(Extraction).where(Extraction.document_id == doc_id).order_by(Extraction.id.desc())).first()
    return DocumentDetail(**DocumentOut.model_validate(doc).model_dump(), extraction=_extraction_out(row) if row else None)


@router.get("/documents/{doc_id}/pages/{page}")
def page_image(doc_id: int, page: int, db: Session = Depends(get_db)) -> Response:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    try:
        pages = preprocess_pages(load_document(Path(doc.storage_path).read_bytes(), doc.filename, get_settings().max_pages))
    except (IngestionError, FileNotFoundError) as exc:
        raise HTTPException(404, "Stored file unavailable") from exc
    if not 0 <= page < len(pages):
        raise HTTPException(404, "Page out of range")
    buf = io.BytesIO()
    pages[page].image.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png")
