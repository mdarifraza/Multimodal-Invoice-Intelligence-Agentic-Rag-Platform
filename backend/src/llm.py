"""LLM / vision provider abstraction. One OpenAI-compatible client covers Groq, OpenAI and Gemini;
the heuristic provider (no network) keeps tests, CI and offline demos fully deterministic."""
from __future__ import annotations

import base64
import io
import logging
import time
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}


class LLMUnavailable(RuntimeError):
    """No usable LLM configured (heuristic mode) or the call failed after retries."""


class LLMProvider(Protocol):
    name: str
    def chat(self, messages: list[dict[str, Any]], *, json_mode: bool = False, images: list[Any] | None = None,
             vision: bool = False, temperature: float = 0.0, max_tokens: int = 1500) -> str: ...


def image_to_data_uri(image: Any, max_side: int = 1600) -> str:
    img = image.copy()
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class NullProvider:
    name = "heuristic"

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        raise LLMUnavailable("heuristic mode: no LLM configured")


class OpenAICompatProvider:
    def __init__(self, name: str, api_key: str, base_url: str, text_model: str, vision_model: str,
                 timeout: float = 60.0, retries: int = 2) -> None:
        self.name, self.api_key, self.base_url = name, api_key, base_url.rstrip("/")
        self.text_model, self.vision_model, self.timeout, self.retries = text_model, vision_model, timeout, retries

    def chat(self, messages, *, json_mode=False, images=None, vision=False, temperature=0.0, max_tokens=1500):  # noqa: ANN001
        msgs = [dict(m) for m in messages]
        if images:
            last = msgs[-1]
            parts = [{"type": "text", "text": last["content"]}] + [
                {"type": "image_url", "image_url": {"url": image_to_data_uri(i)}} for i in images]
            msgs[-1] = {"role": last["role"], "content": parts}
        body: dict[str, Any] = {"model": self.vision_model if (vision or images) else self.text_model,
                                "messages": msgs, "temperature": temperature, "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        last_err: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                r = httpx.post(f"{self.base_url}/chat/completions", json=body, timeout=self.timeout,
                               headers={"Authorization": f"Bearer {self.api_key}"})
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"] or ""
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last_err = exc
                log.warning("LLM call failed (attempt %s): %s", attempt + 1, type(exc).__name__)
                time.sleep(min(2 ** attempt, 4))
        raise LLMUnavailable(f"LLM call failed: {last_err}")


def get_provider(settings) -> LLMProvider:  # noqa: ANN001
    name = settings.llm_provider.lower()
    if name == "heuristic" or not settings.llm_api_key:
        return NullProvider()
    base = settings.llm_base_url or BASE_URLS.get(name)
    if not base:
        raise ValueError(f"Unknown LLM provider '{name}'")
    return OpenAICompatProvider(name, settings.llm_api_key, base, settings.llm_text_model,
                                settings.llm_vision_model, settings.llm_timeout_s, settings.llm_max_retries)
