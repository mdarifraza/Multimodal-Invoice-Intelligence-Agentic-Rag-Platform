"""Small BM25 (Okapi) index with an identifier-aware tokenizer: INV-2026-0042 is kept as one token AND split."""
from __future__ import annotations

import math
import re
from collections import Counter

from rag.retrievers.filters import match_filter
from rag.types import Chunk

STOP = {"the", "a", "an", "of", "is", "was", "what", "which", "who", "for", "to", "in", "on", "and", "or", "me", "my",
        "show", "give", "tell", "all", "from", "with", "by", "are", "did", "does", "how", "much", "many", "this", "that"}


def tokenize(text: str) -> list[str]:
    text = text.lower()
    toks = re.findall(r"\w+", text)
    toks += re.findall(r"\w[\w]*(?:[-/][\w]+)+", text)          # whole identifiers
    return toks


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.docs: dict[str, tuple[Chunk, Counter, int]] = {}
        self.df: Counter = Counter()
        self.total_len = 0

    def add(self, chunk: Chunk) -> None:
        if chunk.id in self.docs:
            self.remove(chunk.id)
        toks = tokenize(chunk.text)
        tf = Counter(toks)
        self.docs[chunk.id] = (chunk, tf, len(toks))
        self.df.update(tf.keys())
        self.total_len += len(toks)

    def remove(self, chunk_id: str) -> None:
        item = self.docs.pop(chunk_id, None)
        if item:
            _, tf, n = item
            self.df.subtract(tf.keys())
            self.total_len -= n

    def search(self, query: str, k: int = 20, filt: dict | None = None) -> list[tuple[Chunk, float]]:
        q = [t for t in tokenize(query) if t not in STOP]
        n_docs = max(len(self.docs), 1)
        avg = self.total_len / n_docs or 1.0
        scored = []
        for chunk, tf, length in self.docs.values():
            if not match_filter(chunk.metadata, filt):
                continue
            s = 0.0
            for t in set(q):
                f = tf.get(t, 0)
                if not f:
                    continue
                idf = math.log(1 + (n_docs - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / avg))
            if s > 0:
                scored.append((chunk, s))
        return sorted(scored, key=lambda x: -x[1])[:k]
