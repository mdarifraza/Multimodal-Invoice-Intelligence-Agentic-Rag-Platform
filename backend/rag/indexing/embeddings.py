"""Embedders. `hash` is a dependency-free feature-hashing embedder (CI/offline); `sbert` uses sentence-transformers."""
from __future__ import annotations

import hashlib
import re

import numpy as np


class Embedder:
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError


class HashingEmbedder(Embedder):
    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _vec(self, text: str) -> np.ndarray:
        toks = re.findall(r"\w+", text.lower())
        v = np.zeros(self.dim, dtype=np.float32)
        feats = [(t, 1.0) for t in toks] + [(f"{a}_{b}", 0.5) for a, b in zip(toks, toks[1:], strict=False)]
        for f, w in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += w * (1.0 if (h >> 63) & 1 else -1.0)
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), dtype=np.float32)


class SentenceTransformerEmbedder(Embedder):
    def __init__(self, model: str) -> None:
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model)
        self.dim = int(self.model.get_sentence_embedding_dimension())

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)


def get_embedder(settings) -> Embedder:  # noqa: ANN001
    if settings.embedding_provider == "sbert":
        return SentenceTransformerEmbedder(settings.embedding_model)
    return HashingEmbedder(settings.embedding_dim)
