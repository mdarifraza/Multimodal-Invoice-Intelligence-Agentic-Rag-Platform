"""Rerankers + contextual compression. Lexical reranker is dependency free; cross-encoder (bge-reranker) is optional."""
from __future__ import annotations

import re

from rag.retrievers.bm25 import STOP, tokenize
from rag.types import Hit


def identifiers(text: str) -> list[str]:
    """Tokens that look like document identifiers, e.g. INV-2026-0042 (letters + digits)."""
    return [t for t in re.findall(r"[A-Za-z][A-Za-z0-9]*(?:[-/_][A-Za-z0-9]+)*", text)
            if re.search(r"\d", t) and re.search(r"[A-Za-z]", t) and len(t) >= 5]


class LexicalReranker:
    def rerank(self, query: str, hits: list[Hit], top_k: int) -> list[Hit]:
        q = [t for t in set(tokenize(query)) if t not in STOP]
        ids = [i.lower() for i in identifiers(query)]
        for h in hits:
            text = h.chunk.text.lower()
            toks = set(tokenize(text))
            cover = sum(1 for t in q if t in toks) / (len(q) or 1)
            id_bonus = 0.5 if ids and any(i in text for i in ids) else 0.0
            kind_bonus = 0.05 if h.chunk.kind == "record" else 0.0
            h.rerank_score = min(cover + id_bonus + kind_bonus, 1.5)
        return sorted(hits, key=lambda h: -(h.rerank_score or 0))[:top_k]


class CrossEncoderReranker:
    def __init__(self, model: str) -> None:
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(model)

    def rerank(self, query: str, hits: list[Hit], top_k: int) -> list[Hit]:
        if not hits:
            return []
        scores = self.model.predict([(query, h.chunk.text) for h in hits])
        for h, s in zip(hits, scores, strict=True):
            h.rerank_score = float(1 / (1 + 2.718281828 ** -float(s)))
        return sorted(hits, key=lambda h: -(h.rerank_score or 0))[:top_k]


def get_reranker(settings):  # noqa: ANN001, ANN201
    if settings.reranker == "cross_encoder":
        return CrossEncoderReranker(settings.reranker_model)
    return LexicalReranker()


def compress(query: str, text: str, max_chars: int = 400) -> str:
    """Contextual compression: keep only the sentences/lines that overlap with the query."""
    q = {t for t in tokenize(query) if t not in STOP}
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n", text) if p.strip()]
    kept = [p for p in parts if q & set(tokenize(p))]
    out = " ".join(kept) or text
    return out[:max_chars]
