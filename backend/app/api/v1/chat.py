from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.v1.deps import protected
from app.core.metrics import RAG_QUERIES
from app.schemas.chat import ChatRequest, ChatResponse, SearchRequest
from app.services.rag_service import get_rag_service
from rag.guardrails import mask_pii
from rag.service import RagService

router = APIRouter(dependencies=protected)


def _ask(req: ChatRequest, svc: RagService) -> ChatResponse:
    ans = svc.ask(req.question, [t.model_dump() for t in req.history])
    RAG_QUERIES.labels(ans.route, str(ans.found).lower()).inc()
    return ChatResponse(answer=ans.answer, route=ans.route, found=ans.found, citations=ans.citations, sql=ans.sql,
                        trace=ans.trace, cached=ans.cached)


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, svc: RagService = Depends(get_rag_service)) -> ChatResponse:
    return _ask(req, svc)


@router.post("/chat/stream")
def chat_stream(req: ChatRequest, svc: RagService = Depends(get_rag_service)) -> StreamingResponse:
    resp = _ask(req, svc)

    def gen() -> Iterator[str]:
        for word in resp.answer.split(" "):
            yield f"data: {json.dumps({'token': word + ' '})}\n\n"
        yield f"event: done\ndata: {resp.model_dump_json(exclude={'answer'})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/search")
def search(req: SearchRequest, svc: RagService = Depends(get_rag_service)) -> list[dict]:
    hits = svc.search(req.query, max(req.top_k * 4, 20), req.filters or None)
    hits = svc.reranker.rerank(req.query, hits, req.top_k)
    return [{"chunk_id": h.chunk.id, "kind": h.chunk.kind, "score": round(h.score, 4), "rerank_score": h.rerank_score,
             "text": mask_pii(h.chunk.text), "metadata": h.chunk.metadata} for h in hits]
