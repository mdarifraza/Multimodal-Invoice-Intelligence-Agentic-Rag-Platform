from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.schemas.document import ExtractionOut
from app.schemas.invoice import InvoiceData


class ReviewItemOut(BaseModel):
    id: int
    extraction_id: int
    document_id: int
    filename: str
    status: str
    reasons: list[str]
    created_at: datetime
    extraction: ExtractionOut | None = None


class ApproveRequest(BaseModel):
    reviewer: str = "reviewer"
    data: InvoiceData | None = None      # edited values; re-validated server side before saving


class RejectRequest(BaseModel):
    reviewer: str = "reviewer"
    reason: str = ""
