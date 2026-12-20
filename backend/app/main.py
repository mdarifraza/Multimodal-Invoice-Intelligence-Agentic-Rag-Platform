from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import request_id_var, setup_logging
from app.core.metrics import REQUEST_LATENCY
from app.db.session import get_engine, init_db, session_factory
from app.services.rag_service import get_rag_service

log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    setup_logging()
    s = get_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    if s.app_env == "dev":
        init_db()                                    # production uses `alembic upgrade head`
    with session_factory()() as db:
        n = get_rag_service().rebuild(db)
    log.info("startup complete: %s approved records indexed, llm=%s, db=%s", n, s.llm_provider, get_engine().dialect.name)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Invoice and Receipt Intelligence Platform", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",")], allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # noqa: ANN001, ANN202
        rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
        request_id_var.set(rid)
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        route = request.scope.get("route")
        REQUEST_LATENCY.labels(request.method, getattr(route, "path", request.url.path)).observe(elapsed)
        response.headers["x-request-id"] = rid
        log.info("request", extra={"path": request.url.path, "status": response.status_code, "latency_ms": round(elapsed * 1000, 1)})
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content={"error": "internal_error", "detail": "Unexpected server error", "request_id": request_id_var.get()})

    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
