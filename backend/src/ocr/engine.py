"""OCR: use the PDF text layer when present, otherwise Tesseract (eng+hin). Returns normalized word boxes."""
from __future__ import annotations

import logging
from collections import defaultdict

from src.ocr.types import OcrWord

log = logging.getLogger(__name__)


def tesseract_available() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:  # noqa: BLE001
        return False


def _tesseract_words(image, page_index: int, lang: str) -> list[OcrWord]:  # noqa: ANN001
    import pytesseract

    try:
        data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:
        log.warning("tesseract language pack %s missing, falling back to eng", lang)
        data = pytesseract.image_to_data(image, lang="eng", output_type=pytesseract.Output.DICT)
    w, h = image.size
    words: list[OcrWord] = []
    for i, text in enumerate(data["text"]):
        text = (text or "").strip()
        conf = float(data["conf"][i])
        if not text or conf < 0:
            continue
        line_id = page_index * 100000 + data["block_num"][i] * 1000 + data["par_num"][i] * 100 + data["line_num"][i]
        words.append(OcrWord(
            text=text, page=page_index, line=line_id, conf=min(conf / 100.0, 1.0),
            x0=data["left"][i] / w, y0=data["top"][i] / h,
            x1=(data["left"][i] + data["width"][i]) / w, y1=(data["top"][i] + data["height"][i]) / h,
        ))
    return words


def run_ocr(pages, lang: str = "eng+hin") -> list[OcrWord]:  # noqa: ANN001
    """pages: list[PageImage]. Native text layer wins; scans go through Tesseract."""
    all_words: list[OcrWord] = []
    use_tess = tesseract_available()
    for page in pages:
        if len(page.native_words) >= 3:
            all_words.extend(page.native_words)
        elif use_tess:
            all_words.extend(_tesseract_words(page.image, page.index, lang))
        else:
            log.warning("page %s has no text layer and Tesseract is unavailable", page.index)
    return all_words


def words_to_text(words: list[OcrWord]) -> str:
    """Rebuild reading-order text, one line per OCR line."""
    lines: dict[int, list[OcrWord]] = defaultdict(list)
    for w in words:
        lines[w.line].append(w)
    ordered = sorted(lines.values(), key=lambda ws: (ws[0].page, min(w.y0 for w in ws)))
    return "\n".join(" ".join(w.text for w in sorted(ws, key=lambda w: w.x0)) for ws in ordered)
