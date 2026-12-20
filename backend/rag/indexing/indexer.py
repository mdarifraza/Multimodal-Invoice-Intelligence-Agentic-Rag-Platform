"""Turn an approved invoice into retrievable chunks: a structured record chunk, one chunk per line item, and
parent/child OCR chunks. All carry rich metadata for self-query filtering and citations."""
from __future__ import annotations

from typing import Any

from rag.indexing.chunking import semantic_split, split_child_chunks
from rag.types import Chunk, IndexDoc


def _bbox(data: dict[str, Any], *fields: str) -> dict | None:
    prov = data.get("provenance") or {}
    for f in fields:
        if prov.get(f):
            return prov[f][0]
    return None


def record_text(d: IndexDoc) -> str:
    data = d.data
    tax = data.get("tax") or {}
    items = "; ".join(f"{li.get('description')} x{li.get('quantity')} = {li.get('amount')}" for li in data.get("line_items", []))
    cur = d.currency or ""
    return (f"Invoice {d.invoice_number} from {d.vendor} dated {d.invoice_date}. Subtotal {data.get('subtotal')} {cur}, "
            f"tax {tax.get('amount')} ({tax.get('rate')}%), total {d.total:.2f} {cur}. Tax ID {tax.get('tax_id')}. Items: {items}.")


def build_chunks(d: IndexDoc, settings, embedder=None) -> tuple[list[Chunk], dict[str, str]]:  # noqa: ANN001
    base = {"doc_id": d.doc_id, "vendor": d.vendor, "invoice_number": d.invoice_number, "invoice_date": d.invoice_date,
            "month": d.month, "year": d.year, "total": d.total, "currency": d.currency}
    chunks = [Chunk(f"d{d.doc_id}:record", record_text(d), {**base, "kind": "record", "page": 0, "bbox": _bbox(d.data, "total", "vendor")}, "record")]
    for i, li in enumerate(d.data.get("line_items", [])):
        text = (f"Line item of invoice {d.invoice_number} from {d.vendor}: {li.get('description')}, quantity {li.get('quantity')}, "
                f"unit price {li.get('unit_price')}, amount {li.get('amount')} {d.currency or ''}")
        chunks.append(Chunk(f"d{d.doc_id}:li{i}", text, {**base, "kind": "line_item", "page": 0, "bbox": _bbox(d.data, "line_items")}, "line_item"))

    parents: dict[str, str] = {}
    if d.ocr_text:
        parent_id = f"d{d.doc_id}:page"
        parents[parent_id] = d.ocr_text
        pieces = (semantic_split(d.ocr_text, embedder) if settings.rag_semantic_chunking and embedder else split_child_chunks(d.ocr_text))
        for i, piece in enumerate(pieces):
            chunks.append(Chunk(f"d{d.doc_id}:ocr{i}", f"{d.vendor} {d.invoice_number}: {piece}",
                                {**base, "kind": "ocr_child", "page": 0, "bbox": None}, "ocr_child",
                                parent_id if settings.rag_parent_child else None))
    return chunks, parents
