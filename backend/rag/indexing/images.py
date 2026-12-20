"""Optional multimodal retrieval: embed page images with CLIP and retrieve pages by text query.
Enabled with RAG_MULTIMODAL=true and the `ml` extra (sentence-transformers). Complements text retrieval for
layout/visual questions (stamps, logos, handwriting) that OCR text does not capture."""
from __future__ import annotations

import numpy as np


class ClipPageIndex:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name)
        self.vecs: list[np.ndarray] = []
        self.meta: list[dict] = []

    def add_pages(self, doc_id: int, images: list, meta: dict) -> None:
        if not images:
            return
        embs = self.model.encode(images, normalize_embeddings=True)
        for page, e in enumerate(embs):
            self.vecs.append(np.asarray(e, dtype=np.float32))
            self.meta.append({**meta, "doc_id": doc_id, "page": page})

    def search(self, query: str, k: int = 3) -> list[tuple[dict, float]]:
        if not self.vecs:
            return []
        q = np.asarray(self.model.encode([query], normalize_embeddings=True)[0], dtype=np.float32)
        sims = np.vstack(self.vecs) @ q
        return [(self.meta[i], float(sims[i])) for i in np.argsort(-sims)[:k]]
