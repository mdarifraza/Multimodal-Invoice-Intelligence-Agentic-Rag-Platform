"""API-key auth and a small in-memory sliding-window rate limiter."""
from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request

from app.core.config import get_settings

_hits: dict[str, deque[float]] = defaultdict(deque)


async def require_api_key(x_api_key: str | None = Header(default=None)) -> str:
    keys = get_settings().api_key_set
    if not keys:                      # auth disabled (dev)
        return "anonymous"
    if x_api_key and any(hmac.compare_digest(x_api_key, k) for k in keys):
        return x_api_key[:6]
    raise HTTPException(status_code=401, detail="Invalid or missing API key")


async def rate_limit(request: Request) -> None:
    limit = get_settings().rate_limit_per_min
    ident = request.headers.get("x-api-key") or (request.client.host if request.client else "anon")
    now = time.monotonic()
    q = _hits[ident]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    q.append(now)


def reset_rate_limiter() -> None:
    _hits.clear()
