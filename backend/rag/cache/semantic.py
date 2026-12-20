"""Semantic cache: reuse an answer when a new question embeds very close to a previous one."""
from __future__ import annotations

import time
from typing import Any

import numpy as np


class SemanticCache:
    def __init__(self, embedder, threshold: float = 0.93, ttl_s: int = 900, max_items: int = 256) -> None:  # noqa: ANN001
        self.embedder, self.threshold, self.ttl, self.max = embedder, threshold, ttl_s, max_items
        self.items: list[tuple[np.ndarray, Any, float]] = []

    def get(self, question: str) -> Any | None:
        if not self.items:
            return None
        q = self.embedder.embed([question])[0]
        now = time.time()
        self.items = [i for i in self.items if now - i[2] < self.ttl]
        best, best_sim = None, 0.0
        for vec, val, _ in self.items:
            sim = float(np.dot(q, vec))
            if sim > best_sim:
                best, best_sim = val, sim
        return best if best_sim >= self.threshold else None

    def put(self, question: str, value: Any) -> None:
        self.items.append((self.embedder.embed([question])[0], value, time.time()))
        self.items = self.items[-self.max:]

    def clear(self) -> None:         # called whenever the index changes so answers never go stale
        self.items = []
