"""Thin client for the FastAPI backend (the Streamlit UI never touches the DB or models directly)."""
from __future__ import annotations

import os
from typing import Any

import requests

API_URL = os.getenv("API_URL", "http://localhost:8000/api/v1").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
TIMEOUT = 120


class ApiError(Exception):
    def __init__(self, status: int, detail: Any) -> None:
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


def _headers() -> dict[str, str]:
    return {"x-api-key": API_KEY} if API_KEY else {}


def _call(method: str, path: str, **kw: Any) -> requests.Response:
    r = requests.request(method, f"{API_URL}{path}", headers=_headers(), timeout=TIMEOUT, **kw)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ApiError(r.status_code, detail)
    return r


def health() -> dict:
    return _call("GET", "/health").json()


def upload(name: str, content: bytes, mime: str) -> dict:
    return _call("POST", "/documents", files={"file": (name, content, mime)}).json()


def page_image(doc_id: int, page: int = 0) -> bytes:
    return _call("GET", f"/documents/{doc_id}/pages/{page}").content


def review_queue(status: str = "pending") -> list[dict]:
    return _call("GET", "/review/queue", params={"status": status}).json()


def review_item(item_id: int) -> dict:
    return _call("GET", f"/review/{item_id}").json()


def approve(item_id: int, reviewer: str, data: dict | None) -> dict:
    return _call("POST", f"/review/{item_id}/approve", json={"reviewer": reviewer, "data": data}).json()


def reject(item_id: int, reviewer: str, reason: str) -> dict:
    return _call("POST", f"/review/{item_id}/reject", json={"reviewer": reviewer, "reason": reason}).json()


def chat(question: str, history: list[dict]) -> dict:
    return _call("POST", "/chat", json={"question": question, "history": history}).json()


def analytics() -> dict:
    return _call("GET", "/analytics/summary").json()


def documents() -> list[dict]:
    return _call("GET", "/documents").json()


def export(fmt: str) -> bytes:
    return _call("GET", "/export", params={"format": fmt}).content
