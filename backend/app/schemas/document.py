from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.schemas.invoice import InvoiceData


class ValidationIssueOut(BaseModel):
    code: str
    message: str
    fields: list[str] = []


class ExtractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    document_id: int
    status: str
    data: InvoiceData
    validation: dict[str, Any]
    routing_reasons: list[str] = []
    created_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    content_type: str
    sha256: str
    pages: int
    status: str
    created_at: datetime


class DocumentDetail(DocumentOut):
    extraction: ExtractionOut | None = None


class ExtractPreview(BaseModel):
    """Stateless /extract result: nothing is saved."""
    data: InvoiceData
    validation: dict[str, Any]
    decision: str
    reasons: list[str]
