from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.invoice import BBox


class Turn(BaseModel):
    role: str            # user | assistant
    content: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    history: list[Turn] = Field(default_factory=list)


class Citation(BaseModel):
    document_id: int | None = None
    invoice_number: str | None = None
    page: int = 0
    bbox: BBox | None = None
    snippet: str = ""


class ChatResponse(BaseModel):
    answer: str
    route: str
    found: bool
    citations: list[Citation] = []
    sql: str | None = None
    trace: list[str] = []
    cached: bool = False


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    filters: dict[str, Any] = Field(default_factory=dict)
