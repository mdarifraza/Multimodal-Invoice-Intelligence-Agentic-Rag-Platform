from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict[str, Any]
    kind: str = "ocr_child"            # record | line_item | ocr_child | page_image
    parent_id: str | None = None
    vector: Any = None


@dataclass
class Hit:
    chunk: Chunk
    score: float
    source: str = "dense"              # dense | bm25 | hybrid | rerank | image
    rerank_score: float | None = None


@dataclass
class IndexDoc:
    doc_id: int
    extraction_id: int
    vendor: str
    invoice_number: str
    invoice_date: str
    month: str
    year: int
    total: float
    currency: str | None
    data: dict[str, Any]
    ocr_text: str = ""
    storage_path: str | None = None
