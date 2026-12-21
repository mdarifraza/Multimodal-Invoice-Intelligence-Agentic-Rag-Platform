"""Vector stores: in-memory (default, exact cosine) and Qdrant (production)."""
from __future__ import annotations

import uuid

import numpy as np

from rag.retrievers.filters import match_filter
from rag.types import Chunk


class InMemoryStore:
    def __init__(self) -> None:
        self.chunks: dict[str, Chunk] = {}

    def add(self, chunks: list[Chunk]) -> None:
        for c in chunks:
            self.chunks[c.id] = c

    def delete_doc(self, doc_id: int) -> None:
        for cid in [i for i, c in self.chunks.items() if c.metadata.get("doc_id") == doc_id]:
            del self.chunks[cid]

    def search(self, vector: np.ndarray, k: int, filt: dict | None = None) -> list[tuple[Chunk, float]]:
        cands = [c for c in self.chunks.values() if c.vector is not None and match_filter(c.metadata, filt)]
        if not cands:
            return []
        mat = np.vstack([c.vector for c in cands])
        sims = mat @ vector
        order = np.argsort(-sims)[:k]
        return [(cands[i], float(sims[i])) for i in order]

    def count(self) -> int:
        return len(self.chunks)


class QdrantStore:
    """Dense vectors live in Qdrant; payload carries text + metadata. Requires a running Qdrant (see docker-compose)."""

    def __init__(self, url: str, collection: str, dim: int) -> None:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        self.client = QdrantClient(url=url)
        self.collection = collection
        if not self.client.collection_exists(collection):
            self.client.create_collection(collection, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))

    @staticmethod
    def _pid(chunk_id: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))

    def add(self, chunks: list[Chunk]) -> None:
        from qdrant_client.models import PointStruct
        pts = [PointStruct(id=self._pid(c.id), vector=c.vector.tolist(),
                           payload={"cid": c.id, "text": c.text, "kind": c.kind, "parent_id": c.parent_id, **c.metadata})
               for c in chunks if c.vector is not None]
        if pts:
            self.client.upsert(self.collection, pts)

    def delete_doc(self, doc_id: int) -> None:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue
        self.client.delete(self.collection, FilterSelector(filter=Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])))

    def _filter(self, filt: dict | None):  # noqa: ANN202
        from qdrant_client.models import FieldCondition, Filter, MatchValue, Range
        if not filt:
            return None
        must: list = []
        for key, val in filt.items():
            if val is None:
                continue
            if key == "total_gt":
                must.append(FieldCondition(key="total", range=Range(gt=float(val))))
            elif key == "total_lt":
                must.append(FieldCondition(key="total", range=Range(lt=float(val))))
            elif key in ("vendor", "month", "year", "doc_id", "currency", "kind"):
                must.append(FieldCondition(key=key, match=MatchValue(value=val)))
        return Filter(must=must) if must else None

    def search(self, vector: np.ndarray, k: int, filt: dict | None = None) -> list[tuple[Chunk, float]]:
        res = self.client.query_points(self.collection, query=vector.tolist(), limit=k, query_filter=self._filter(filt), with_payload=True).points
        out = []
        for p in res:
            pl = dict(p.payload or {})
            out.append((Chunk(pl.pop("cid"), pl.pop("text"), pl, pl.pop("kind", "ocr_child"), pl.pop("parent_id", None)), float(p.score)))
        return out

    def count(self) -> int:
        return int(self.client.count(self.collection).count)


def get_store(settings, dim: int):  # noqa: ANN001, ANN201
    if settings.vector_store == "qdrant":
        return QdrantStore(settings.qdrant_url, settings.qdrant_collection, dim)
    return InMemoryStore()
