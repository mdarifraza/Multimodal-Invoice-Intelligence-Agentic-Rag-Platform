from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OcrWord:
    """A word with a bounding box normalized to 0..1 of its page."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page: int = 0
    line: int = 0
    conf: float = 1.0
