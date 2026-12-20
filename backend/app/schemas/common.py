from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    error: str
    detail: Any | None = None
    request_id: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    llm_provider: str
    database: str
