"""Deterministic regex extractor over OCR text. It is the offline fallback and the CI baseline; the vision LLM
path replaces it when a provider is configured."""
from __future__ import annotations

import re
from decimal import Decimal

from app.schemas.invoice import InvoiceData, LineItem, TaxInfo, parse_amount, parse_date

_AMT = r"-?[\d,]+(?:\.\d{1,2})?"
_DATE_PATTERNS = [r"\d{4}-\d{2}-\d{2}", r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}", r"\d{1,2}[ \-][A-Za-z]{3,9}\.?[ \-,]+\d{2,4}",
                  r"[A-Za-z]{3,9}\.? \d{1,2}, \d{4}"]
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_SYMBOLS = re.compile(r"[â‚¹$â‚¬Â£]|\bRs\.?|\bINR\b|\bUSD\b|\bEUR\b|\bAED\b|\bSAR\b", re.I)


def _currency(text: str) -> str | None:
    t = text
    for code, pat in (("INR", r"â‚¹|\bRs\.?|\bINR\b"), ("USD", r"\$|\bUSD\b"), ("EUR", r"â‚¬|\bEUR\b"),
                      ("GBP", r"Â£|\bGBP\b"), ("AED", r"\bAED\b"), ("SAR", r"\bSAR\b")):
        if re.search(pat, t, re.I if code != "INR" else re.I):
            return code
    return None


def _last_amount(line: str) -> Decimal | None:
    nums = re.findall(_AMT, _SYMBOLS.sub(" ", line))
    nums = [n for n in nums if re.search(r"\d", n)]
    return parse_amount(nums[-1]) if nums else None


def heuristic_extract(text: str) -> InvoiceData:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    conf: dict[str, float] = {}
    inv = InvoiceData()

    for ln in lines[:6]:                                   # vendor: first meaningful line
        if re.search(r"[A-Za-z]{3,}", ln) and not re.search(r"\b(tax invoice|invoice|receipt|bill)\b", ln, re.I):
            inv.vendor, conf["vendor"] = ln, 0.9
            break

    for m in re.finditer(r"\b(?:invoice|inv|bill|receipt)[ \t]*(?:no\.?|number|num|#)?[ \t]*[:#\-]?[ \t]*((?=[A-Z0-9\-/]*\d)[A-Z0-9][A-Z0-9\-/]{2,})", text, re.I):
        if re.search(r"\d", m.group(1)):
            inv.invoice_number, conf["invoice_number"] = m.group(1).strip("-/"), 0.92
            break

    date_lines = [ln for ln in lines if re.search(r"date", ln, re.I) and not re.search(r"due", ln, re.I)] + lines
    for ln in date_lines:
        for pat in _DATE_PATTERNS:
            dm = re.search(pat, ln)
            if dm:
                try:
                    inv.invoice_date, conf["invoice_date"] = parse_date(dm.group(0)), 0.92
                except ValueError:
                    continue
                break
        if inv.invoice_date:
            break

    gst = _GSTIN.search(text)
    tax = TaxInfo()
    if gst:
        tax.tax_id, conf["tax_id"] = gst.group(0), 0.95
    else:
        tid = re.search(r"(?:vat|tax|gstin|trn)\s*(?:id|no\.?|number|reg\w*)?\s*[:#]\s*([A-Z0-9][A-Z0-9\-]{5,19})", text, re.I)
        if tid:
            tax.tax_id, conf["tax_id"] = tid.group(1).upper(), 0.8

    for i, ln in enumerate(lines):`r`n        low = ln.lower()
        amount = _last_amount(ln)
        if amount is None:
            continue
        if re.search(r"sub\s*-?\s*total", low):
            inv.subtotal, conf["subtotal"] = amount, 0.92
        elif (re.search(r"\b(gst|igst|cgst|sgst|vat|tax)\b", low) and tax.amount is None
              and not re.search(r"\b(?:tax|vat|gst)\s*(?:id|no\.?|number|reg\w*)\b|gstin|\btrn\b|tax invoice", low)):
            rate = re.search(r"(\d+(?:\.\d+)?)\s*%", ln)
            if rate:
                tax.rate = Decimal(rate.group(1))
                ln_wo_rate = ln.replace(rate.group(0), " ")
                amount = _last_amount(ln_wo_rate) or amount
            tax.amount, conf["tax"] = amount, 0.9
        elif re.search(r"\btotal\b", low) and not re.search(r"sub\s*-?\s*total", low):
            inv.total, conf["total"] = amount, 0.92          # last "total" line wins (grand total)
    inv.tax = tax

    inv.currency = _currency(text)
    if inv.currency:
        conf["currency"] = 0.9

    items: list[LineItem] = []
    row = re.compile(rf"^(?P<d>.+?)\s+(?P<q>\d+(?:\.\d+)?)\s+(?P<p>{_AMT})\s+(?P<a>{_AMT})$")
    for ln in lines:
        if re.search(r"sub\s*-?\s*total|\btotal\b|\b(gst|vat|tax)\b", ln, re.I):
            continue
        rm = row.match(_SYMBOLS.sub("", ln).strip())
        if rm and re.search(r"[A-Za-z]", rm.group("d")):
            items.append(LineItem.model_validate({"description": rm.group("d").strip(), "quantity": rm.group("q"),
                                                  "unit_price": rm.group("p"), "amount": rm.group("a")}))
    inv.line_items = items
    if items:
        conf["line_items"] = 0.9
    inv.llm_confidence = conf
    return inv

