"""Provenance: map every extracted value back to OCR word boxes (the page region it came from)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

from app.schemas.invoice import BBox, InvoiceData
from src.ocr.types import OcrWord

CURRENCY_TOKENS = {
    "INR": ["rs", "inr", "₹"], "USD": ["usd", "$"], "EUR": ["eur", "€"], "GBP": ["gbp", "£"],
    "AED": ["aed"], "SAR": ["sar"],
}


@dataclass
class FieldMatch:
    boxes: list[BBox] = field(default_factory=list)
    score: float = 0.0          # how well the value matches the page text (0..1)
    ocr_conf: float = 1.0       # mean OCR confidence of the matched words


def _norm(s: str) -> str:
    return re.sub(r"[^\w]", "", s.lower())


def _union(words: list[OcrWord]) -> list[BBox]:
    by_page: dict[int, list[OcrWord]] = {}
    for w in words:
        by_page.setdefault(w.page, []).append(w)
    return [BBox(page=p, x0=min(w.x0 for w in ws), y0=min(w.y0 for w in ws), x1=max(w.x1 for w in ws), y1=max(w.y1 for w in ws))
            for p, ws in by_page.items()]


def _match(words: list[OcrWord], score: float) -> FieldMatch:
    if not words:
        return FieldMatch()
    return FieldMatch(_union(words), score, sum(w.conf for w in words) / len(words))


def _windows(words: list[OcrWord], max_len: int):
    for i in range(len(words)):
        for n in range(1, max_len + 1):
            win = words[i:i + n]
            if len(win) == n and len({w.line for w in win}) == 1:
                yield win


def _find_exact(candidates: set[str], words: list[OcrWord], max_len: int = 3) -> list[list[OcrWord]]:
    wanted = {_norm(c) for c in candidates if c}
    return [list(win) for win in _windows(words, max_len) if _norm("".join(w.text for w in win)) in wanted]


def _number_words(value: Decimal, words: list[OcrWord]) -> list[OcrWord]:
    hits = []
    for w in words:
        for grp in re.findall(r"\d[\d,]*(?:\.\d+)?", w.text):
            try:
                if Decimal(grp.replace(",", "")) == value:
                    hits.append(w)
                    break
            except InvalidOperation:
                continue
    return hits


def _line_texts(words: list[OcrWord]) -> dict[int, str]:
    out: dict[int, list[str]] = {}
    for w in words:
        out.setdefault(w.line, []).append(w.text.lower())
    return {k: " ".join(v) for k, v in out.items()}


def _amount_match(value: Decimal | None, words: list[OcrWord], hint: str | None, last: bool, exclude: str | None = None) -> FieldMatch:
    if value is None:
        return FieldMatch()
    hits = _number_words(value, words)
    if not hits:
        return FieldMatch()
    lines = _line_texts(words)
    if hint:
        hinted = [w for w in hits if re.search(hint, lines[w.line]) and not (exclude and re.search(exclude, lines[w.line]))]
        if hinted:
            hits = hinted
    return _match([hits[-1] if last else hits[0]], 1.0)


def _date_variants(d: date) -> set[str]:
    return {
        f"{d.day} {d:%b} {d.year}", f"{d.day}/{d.month}/{d.year}", f"{d.day} {d:%B} {d.year}",
        d.strftime("%d %b %Y"), d.strftime("%d/%m/%Y"), d.strftime("%d-%m-%Y"), d.strftime("%Y-%m-%d"),
        d.strftime("%d.%m.%Y"), d.strftime("%d-%b-%Y"), d.strftime("%b %d, %Y"), d.strftime("%B %d, %Y"),
    }


def _fuzzy_text(value: str, words: list[OcrWord]) -> FieldMatch:
    tokens = [_norm(t) for t in value.split() if _norm(t)]
    if not tokens:
        return FieldMatch()
    best: tuple[float, list[OcrWord]] = (0.0, [])
    for win in _windows(words, len(tokens)):
        if len(win) != len(tokens):
            continue
        score = sum(SequenceMatcher(None, t, _norm(w.text)).ratio() for t, w in zip(tokens, win, strict=True)) / len(tokens)
        if score > best[0]:
            best = (score, list(win))
    return _match(best[1], best[0]) if best[0] >= 0.7 else FieldMatch()


def locate_fields(inv: InvoiceData, words: list[OcrWord]) -> dict[str, FieldMatch]:
    out: dict[str, FieldMatch] = {}
    if inv.vendor:
        out["vendor"] = _fuzzy_text(inv.vendor, words)
    if inv.invoice_number:
        hits = _find_exact({inv.invoice_number}, words)
        out["invoice_number"] = _match(hits[0], 1.0) if hits else _fuzzy_text(inv.invoice_number, words)
    if inv.invoice_date:
        hits = _find_exact(_date_variants(inv.invoice_date), words)
        out["invoice_date"] = _match(hits[0], 1.0) if hits else FieldMatch()
    if inv.tax.tax_id:
        hits = _find_exact({inv.tax.tax_id}, words, 1)
        out["tax_id"] = _match(hits[0], 1.0) if hits else FieldMatch()
    out["subtotal"] = _amount_match(inv.subtotal, words, r"sub\s*-?\s*total", last=False)
    out["total"] = _amount_match(inv.total, words, r"total", last=True, exclude=r"sub\s*-?\s*total")
    if inv.tax.amount is not None:
        out["tax"] = _amount_match(inv.tax.amount, words, r"gst|vat|tax", last=True)
    elif inv.tax.rate is not None:
        rate = str(inv.tax.rate.normalize())
        rate_hits = [w for w in words if re.search(rf"(?<!\d){re.escape(rate)}(\.0+)?\s*%", w.text)]
        out["tax"] = _match(rate_hits[:1], 1.0)
    if inv.line_items:
        used: set[int] = set()
        boxes: list[OcrWord] = []
        found = 0
        for li in inv.line_items:
            if li.amount is None:
                continue
            for w in _number_words(li.amount, words):
                if id(w) not in used:
                    used.add(id(w)); boxes.append(w); found += 1
                    break
        out["line_items"] = _match(boxes, found / len(inv.line_items))
    if inv.currency:
        toks = CURRENCY_TOKENS.get(inv.currency, [inv.currency.lower()])
        cur_hits = [w for w in words if any((re.search(rf"(?<![a-z]){re.escape(t)}(?![a-z])", w.text.lower()) if t.isalpha()
                                          else t in w.text) for t in toks)]
        out["currency"] = _match(cur_hits[:1], 1.0) if cur_hits else FieldMatch(score=0.6)
    return out


def attach_provenance(inv: InvoiceData, matches: dict[str, FieldMatch]) -> None:
    inv.provenance = {k: m.boxes for k, m in matches.items() if m.boxes}
