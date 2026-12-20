"""RagService: owns the indexes (dense store + BM25 + parent store + record registry) and exposes search / ask."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from rag.agent_graph import AgentAnswer, RagAgent
from rag.cache import SemanticCache
from rag.indexing import build_chunks, get_embedder, get_store
from rag.query_transform import QueryTransformer
from rag.rerank import get_reranker
from rag.retrievers import BM25Index, rrf
from rag.text2sql import Text2SQL
from rag.types import Hit, IndexDoc

log = logging.getLogger(__name__)


class RagService:
    def __init__(self, settings, provider, engine) -> None:  # noqa: ANN001
        self.settings, self.provider, self.engine = settings, provider, engine
        self.embedder = get_embedder(settings)
        self.store = get_store(settings, self.embedder.dim)
        self.bm25 = BM25Index()
        self.parents: dict[str, str] = {}
        self.records: dict[int, dict[str, Any]] = {}
        self.transformer = QueryTransformer(provider)
        self.reranker = get_reranker(settings)
        self.text2sql = Text2SQL(engine, provider)
        self.cache = SemanticCache(self.embedder) if settings.rag_cache else None
        self.clip = None
        if settings.rag_multimodal:
            try:
                from rag.indexing.images import ClipPageIndex
                self.clip = ClipPageIndex(settings.clip_model)
            except Exception:  # noqa: BLE001
                log.warning("multimodal retrieval disabled: sentence-transformers/CLIP not available")
        self.agent = RagAgent(self)

    # ---- indexing -------------------------------------------------------------------------------
    def index_doc(self, d: IndexDoc) -> None:
        self.remove_doc(d.doc_id)
        chunks, parents = build_chunks(d, self.settings, self.embedder)
        vecs = self.embedder.embed([c.text for c in chunks])
        for c, v in zip(chunks, vecs, strict=True):
            c.vector = v
            self.bm25.add(c)
        self.store.add(chunks)
        self.parents.update(parents)
        meta = chunks[0].metadata
        self.records[d.doc_id] = {"meta": meta, "data": d.data, "text": chunks[0].text}
        if self.clip is not None and d.storage_path:
            try:
                from src.ingestion import load_document
                with open(d.storage_path, "rb") as fh:
                    imgs = [p.image for p in load_document(fh.read(), d.storage_path)]
                self.clip.add_pages(d.doc_id, imgs, {"invoice_number": d.invoice_number, "vendor": d.vendor})
            except Exception:  # noqa: BLE001
                log.exception("page-image indexing failed for doc %s", d.doc_id)
        if self.cache:
            self.cache.clear()

    def remove_doc(self, doc_id: int) -> None:
        for cid in [i for i in list(self.bm25.docs) if i.startswith(f"d{doc_id}:")]:
            self.bm25.remove(cid)
        self.store.delete_doc(doc_id)
        self.parents.pop(f"d{doc_id}:page", None)
        self.records.pop(doc_id, None)

    def index_record(self, rec, ocr_text: str = "") -> None:  # noqa: ANN001
        self.index_doc(IndexDoc(doc_id=rec.document_id, extraction_id=rec.extraction_id, vendor=rec.vendor,
                                invoice_number=rec.invoice_number, invoice_date=rec.invoice_date.isoformat(),
                                month=rec.invoice_month, year=rec.invoice_year, total=float(rec.total), currency=rec.currency,
                                data=rec.data, ocr_text=ocr_text))

    def rebuild(self, db: Session) -> int:
        from app.db.models import ApprovedRecord, Extraction
        rows = db.execute(select(ApprovedRecord, Extraction.ocr_text).join(Extraction, Extraction.id == ApprovedRecord.extraction_id)).all()
        for rec, text in rows:
            self.index_record(rec, text)
        return len(rows)

    # ---- retrieval ------------------------------------------------------------------------------
    def known_vendors(self) -> list[str]:
        return sorted({r["meta"]["vendor"] for r in self.records.values()})

    def search(self, query: str, k: int = 20, filt: dict | None = None) -> list[Hit]:
        dense = self.store.search(self.embedder.embed([query])[0], k, filt)
        if not self.settings.rag_hybrid:
            return [Hit(c, s, "dense") for c, s in dense]
        sparse = self.bm25.search(query, k, filt)
        return rrf([[c for c, _ in dense], [c for c, _ in sparse]], top=k)

    def ask(self, question: str, history: list[dict] | None = None) -> AgentAnswer:
        if self.cache and not history and (hit := self.cache.get(question)):
            cached: AgentAnswer = hit
            return AgentAnswer(cached.answer, cached.route, cached.found, cached.citations, cached.sql, [*cached.trace, "semantic cache hit"], True)
        ans = self.agent.run(question, history)
        if self.cache and not history and ans.found:
            self.cache.put(question, ans)
        return ans
