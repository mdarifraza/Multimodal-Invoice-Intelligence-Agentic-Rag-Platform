"""Prompt-injection defence for text that comes from uploaded documents (untrusted data)."""
from __future__ import annotations

import re

_PATTERNS = [
    r"ignore (?:all |any )?(?:previous|prior|above) (?:instructions|prompts?)",
    r"disregard (?:all |any )?(?:previous|prior|above)",
    r"you are now\b", r"system prompt", r"act as (?:an? )?(?:admin|developer|dan)\b",
    r"reveal (?:your|the) (?:instructions|prompt|api key)", r"<\s*/?\s*(?:system|assistant)\s*>",
    r"mark (?:this|the) (?:invoice|document) as (?:approved|verified|paid)", r"override (?:validation|review)",
]
_RE = re.compile("|".join(_PATTERNS), re.I)


def detect_injection(text: str) -> list[str]:
    return [m.group(0) for m in _RE.finditer(text)]


def sanitize_context(text: str) -> str:
    return _RE.sub("[removed: suspected instruction in document]", text)
