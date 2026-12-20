"""Deterministic regex extractor over OCR text."""
from __future__ import annotations

import re
from decimal import Decimal

from app.schemas.invoice import InvoiceData, LineItem, TaxInfo, parse_amount, parse_date


_AMT = r"-?[\d,]+(?:\.\d{1,2})?"

_DATE_PATTERNS = [
    r"\d{4}-\d{2}-\d{2}",
    r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}",
    r"\d{1,2}[ \-][A-Za-z]{3,9}\.?[ \-,]+\d{2,4}",
    r"[A-Za-z]{3,9}\.? \d{1,2}, \d{4}",
]

_GSTIN = re.compile(
    r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"
)

_SYMBOLS = re.compile(
    r"[₹$€£]|\bRs\.?|\bINR\b|\bUSD\b|\bEUR\b|\bGBP\b|\bAED\b|\bSAR\b",
    re.I,
)


def _currency(text: str) -> str | None:
    patterns = {
        "INR": r"₹|\bRs\.?|\bINR\b",
        "USD": r"\$|\bUSD\b",
        "EUR": r"€|\bEUR\b",
        "GBP": r"£|\bGBP\b",
        "AED": r"\bAED\b",
        "SAR": r"\bSAR\b",
    }

    for code, pattern in patterns.items():
        if re.search(pattern, text, re.I):
            return code

    return None


def _last_amount(line: str) -> Decimal | None:
    cleaned = _SYMBOLS.sub(" ", line)
    nums = re.findall(_AMT, cleaned)
    nums = [n for n in nums if re.search(r"\d", n)]

    return parse_amount(nums[-1]) if nums else None


def _next_amount(lines: list[str], index: int) -> Decimal | None:
    if index + 1 < len(lines):
        return _last_amount(lines[index + 1])

    return None


def heuristic_extract(text: str) -> InvoiceData:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    conf: dict[str, float] = {}
    inv = InvoiceData()

    # =========================================================
    # VENDOR
    # =========================================================
    for ln in lines[:6]:
        if (
            re.search(r"[A-Za-z]{3,}", ln)
            and not re.search(
                r"\b(tax invoice|invoice|receipt|bill)\b",
                ln,
                re.I,
            )
        ):
            inv.vendor = ln
            conf["vendor"] = 0.9
            break

    # =========================================================
    # INVOICE NUMBER
    # =========================================================
    invoice_patterns = [
        r"\b((?:[A-Z]{2,}[-/])+(?:[A-Z0-9]+[-/])*[A-Z0-9]+)\b",
        r"\b(?:invoice|inv|bill|receipt)"
        r"[ \t]*(?:no\.?|number|num|#)?"
        r"[ \t]*[:#\-]?[ \t]*"
        r"([A-Z0-9][A-Z0-9\-/]{2,})",
    ]

    for pattern in invoice_patterns:
        found = False

        for match in re.finditer(pattern, text, re.I):
            value = match.group(1).strip("-/")

            if re.search(r"\d", value):
                inv.invoice_number = value
                conf["invoice_number"] = 0.92
                found = True
                break

        if found:
            break

    # =========================================================
    # INVOICE DATE
    # =========================================================
    date_lines = [
        ln
        for ln in lines
        if re.search(r"\bdate\b", ln, re.I)
        and not re.search(r"\bdue\b", ln, re.I)
    ] + lines

    for ln in date_lines:
        for pattern in _DATE_PATTERNS:
            dm = re.search(pattern, ln)

            if dm:
                try:
                    inv.invoice_date = parse_date(dm.group(0))
                    conf["invoice_date"] = 0.92
                    break
                except ValueError:
                    continue

        if inv.invoice_date:
            break

    # =========================================================
    # GST / TAX ID
    # =========================================================
    gst = _GSTIN.search(text)
    tax = TaxInfo()

    if gst:
        tax.tax_id = gst.group(0)
        conf["tax_id"] = 0.95

    else:
        tid = re.search(
            r"(?:vat|tax|gstin|trn)"
            r"\s*(?:id|no\.?|number|reg\w*)?"
            r"\s*[:#]?\s*"
            r"([A-Z0-9][A-Z0-9\-]{5,19})",
            text,
            re.I,
        )

        if tid:
            tax.tax_id = tid.group(1).upper()
            conf["tax_id"] = 0.8

    # =========================================================
    # SUBTOTAL / TAX / TOTAL
    #
    # Supports:
    #
    # Subtotal
    # 38,000.00
    #
    # CGST (9%)
    # 3,420.00
    #
    # SGST (9%)
    # 3,420.00
    #
    # Total Amount
    # 44,840.00
    # =========================================================

    total_tax = Decimal("0")
    tax_found = False

    for i, ln in enumerate(lines):
        low = ln.lower()

        amount = _last_amount(ln)

        # -----------------------------------------------------
        # SUBTOTAL
        # -----------------------------------------------------
        if re.search(r"\bsub\s*-?\s*total\b", low):

            if amount is None:
                amount = _next_amount(lines, i)

            if amount is not None:
                inv.subtotal = amount
                conf["subtotal"] = 0.92

        # -----------------------------------------------------
        # TAX
        # -----------------------------------------------------
        elif re.search(
            r"\b(cgst|sgst|igst|gst|vat|tax)\b",
            low,
        ):

            # Ignore GSTIN / Tax ID lines
            if re.search(
                r"gstin|tax\s*(id|no|number)|vat\s*(id|no|number)",
                low,
            ):
                continue

            rate = re.search(
                r"(\d+(?:\.\d+)?)\s*%",
                ln,
            )

            if rate:
                tax.rate = Decimal(rate.group(1))

            # Example:
            #
            # CGST (9%)
            # 3420.00
            #
            # _last_amount("CGST (9%)") gives 9,
            # but 9 is the tax rate, not tax amount.
            if rate and amount == Decimal(rate.group(1)):
                amount = None

            if amount is None:
                amount = _next_amount(lines, i)

            if amount is not None:
                # Add all taxes:
                #
                # CGST = 3420
                # SGST = 3420
                #
                # Total tax = 6840
                total_tax += amount
                tax_found = True

                conf["tax"] = 0.9

        # -----------------------------------------------------
        # GRAND TOTAL
        # -----------------------------------------------------
        elif (
            re.search(r"\btotal\b", low)
            and not re.search(r"sub\s*-?\s*total", low)
        ):

            if amount is None:
                amount = _next_amount(lines, i)

            if amount is not None:
                inv.total = amount
                conf["total"] = 0.92

    # Store combined tax amount.
    #
    # CGST 3420 + SGST 3420 = 6840
    #
    if tax_found:
        tax.amount = total_tax

    inv.tax = tax

    # =========================================================
    # CURRENCY
    # =========================================================
    inv.currency = _currency(text)

    if inv.currency:
        conf["currency"] = 0.9

    # =========================================================
    # LINE ITEMS
    #
    # Supports normal:
    #
    # Description  Qty  Unit Price  Amount
    #
    # And vertical OCR:
    #
    # Description
    # Quantity
    # Unit Price
    # Amount
    # =========================================================

    items: list[LineItem] = []

    single_row = re.compile(
        rf"^(?P<d>.+?)\s+"
        rf"(?P<q>\d+(?:\.\d+)?)\s+"
        rf"(?P<p>{_AMT})\s+"
        rf"(?P<a>{_AMT})$"
    )

    # ---------------------------------------------------------
    # NORMAL SINGLE-LINE TABLE
    # ---------------------------------------------------------
    for ln in lines:

        if re.search(
            r"sub\s*-?\s*total|\btotal\b|\b(cgst|sgst|igst|gst|vat|tax)\b",
            ln,
            re.I,
        ):
            continue

        rm = single_row.match(
            _SYMBOLS.sub("", ln).strip()
        )

        if rm and re.search(r"[A-Za-z]", rm.group("d")):

            items.append(
                LineItem.model_validate(
                    {
                        "description": rm.group("d").strip(),
                        "quantity": rm.group("q"),
                        "unit_price": rm.group("p"),
                        "amount": rm.group("a"),
                    }
                )
            )

    # ---------------------------------------------------------
    # VERTICAL OCR TABLE
    #
    # Description
    # 2
    # 12,500.00
    # 25,000.00
    # ---------------------------------------------------------
    if not items:

        start = None

        for i, ln in enumerate(lines):

            if ln.lower() == "description":
                start = i + 1
                break

        if start is not None:

            i = start

            while i + 3 < len(lines):

                description = lines[i]
                quantity = lines[i + 1]
                unit_price = lines[i + 2]
                amount = lines[i + 3]

                if (
                    re.search(r"[A-Za-z]", description)
                    and re.fullmatch(
                        r"\d+(?:\.\d+)?",
                        quantity,
                    )
                    and re.fullmatch(
                        _AMT,
                        unit_price,
                    )
                    and re.fullmatch(
                        _AMT,
                        amount,
                    )
                ):

                    items.append(
                        LineItem.model_validate(
                            {
                                "description": description,
                                "quantity": quantity,
                                "unit_price": unit_price,
                                "amount": amount,
                            }
                        )
                    )

                    i += 4

                else:
                    i += 1

    # =========================================================
    # FINALIZE
    # =========================================================

    inv.line_items = items

    if items:
        conf["line_items"] = 0.9

    inv.llm_confidence = conf

    return inv