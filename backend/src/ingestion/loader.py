"""Load PDFs / images into page images (+ native text-layer words). Handles multi-page and blank pages."""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
import pymupdf
from PIL import Image, ImageSequence

from src.ocr.types import OcrWord

ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}


class IngestionError(ValueError):
    """Corrupt, unsupported or empty document."""


@dataclass
class PageImage:
    index: int
    image: Image.Image
    native_words: list[OcrWord] = field(default_factory=list)


def is_blank(image: Image.Image, ink_ratio: float = 0.0004) -> bool:
    arr = np.asarray(image.convert("L"))
    return float((arr < 200).mean()) < ink_ratio


def sniff_kind(content: bytes) -> str:
    if content.startswith(b"%PDF"):
        return "pdf"
    if content[:8].startswith(b"\x89PNG") or content[:3] == b"\xff\xd8\xff" or content[:4] in (b"II*\x00", b"MM\x00*") \
            or content[:4] == b"RIFF" or content[:2] == b"BM":
        return "image"
    return "unknown"


def load_document(content: bytes, filename: str = "", max_pages: int = 20, dpi: int = 170) -> list[PageImage]:
    kind = sniff_kind(content)
    if kind == "unknown":
        raise IngestionError("Unsupported or corrupt file (not a PDF or image)")
    pages: list[PageImage] = []
    try:
        if kind == "pdf":
            doc = pymupdf.open(stream=content, filetype="pdf")
            for i, page in enumerate(doc):  # type: ignore[var-annotated,arg-type]
                if i >= max_pages:
                    break
                pix = page.get_pixmap(dpi=dpi)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                rect = page.rect
                words = []
                for x0, y0, x1, y1, text, block, line, _ in page.get_text("words"):
                    words.append(OcrWord(
                        text=text, page=len(pages), line=len(pages) * 100000 + block * 1000 + line,
                        x0=x0 / rect.width, y0=y0 / rect.height, x1=x1 / rect.width, y1=y1 / rect.height,
                    ))
                pages.append(PageImage(index=len(pages), image=img, native_words=words))
        else:
            with Image.open(io.BytesIO(content)) as im:
                for frame in ImageSequence.Iterator(im):
                    if len(pages) >= max_pages:
                        break
                    pages.append(PageImage(index=len(pages), image=frame.convert("RGB").copy()))
    except IngestionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise IngestionError(f"Could not read document: {exc}") from exc

    kept = [p for p in pages if p.native_words or not is_blank(p.image)]
    if not kept:
        raise IngestionError("Document contains no readable content (blank pages)")
    for new_idx, p in enumerate(kept):       # re-index after dropping blank pages
        if p.index != new_idx:
            for w in p.native_words:
                w.page = new_idx
                w.line = w.line % 100000 + new_idx * 100000
            p.index = new_idx
    return kept
