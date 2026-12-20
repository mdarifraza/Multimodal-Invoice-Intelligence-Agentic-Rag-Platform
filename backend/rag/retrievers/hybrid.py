"""Dense + BM25 retrieval fused with Reciprocal Rank Fusion."""
from __future__ import annotations

from rag.types import Chunk, Hit


def rrf(rank_lists: list[list[Chunk]], k: int = 60, top: int = 20) -> list[Hit]:
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for lst in rank_lists:
        for rank, ch in enumerate(lst):
            scores[ch.id] = scores.get(ch.id, 0.0) + 1.0 / (k + rank + 1)
            chunks[ch.id] = ch
    return [Hit(chunks[i], s, "hybrid") for i, s in sorted(scores.items(), key=lambda x: -x[1])[:top]]
