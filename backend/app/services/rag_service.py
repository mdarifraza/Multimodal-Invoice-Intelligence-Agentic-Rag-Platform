from __future__ import annotations

from app.core.config import get_settings
from app.db.session import get_engine
from rag.service import RagService
from src.llm import get_provider

_service: RagService | None = None


def get_rag_service() -> RagService:
    global _service
    if _service is None:
        s = get_settings()
        _service = RagService(s, get_provider(s), get_engine())
    return _service


def reset_rag_service() -> None:
    global _service
    _service = None
