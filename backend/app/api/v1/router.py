from fastapi import APIRouter

from app.api.v1 import analytics, chat, documents, export, health, review

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(documents.router, tags=["documents"])
api_router.include_router(review.router, tags=["review"])
api_router.include_router(chat.router, tags=["rag"])
api_router.include_router(export.router, tags=["export"])
api_router.include_router(analytics.router, tags=["analytics"])
