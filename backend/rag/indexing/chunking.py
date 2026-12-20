"""Chunking: line-aware child chunks (retrieval units) under page-level parents (context units), plus optional
semantic splitting that breaks where adjacent-line embeddings diverge."""
from __future__ import annotations

import numpy as np


def split_child_chunks(text: str, size: int = 320, overlap_lines: int = 1) -> list[str]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for ln in lines:
        if cur and cur_len + len(ln) > size:
            chunks.append("\n".join(cur))
            cur = cur[-overlap_lines:] if overlap_lines else []
            cur_len = sum(len(x) for x in cur)
        cur.append(ln)
        cur_len += len(ln)
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def semantic_split(text: str, embedder, threshold: float = 0.1, min_lines: int = 2) -> list[str]:  # noqa: ANN001
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) <= min_lines:
        return ["\n".join(lines)] if lines else []
    vecs = embedder.embed(lines)
    groups, cur = [], [lines[0]]
    for i in range(1, len(lines)):
        sim = float(np.dot(vecs[i - 1], vecs[i]))
        if sim < threshold and len(cur) >= min_lines:
            groups.append("\n".join(cur))
            cur = []
        cur.append(lines[i])
    groups.append("\n".join(cur))
    return groups
