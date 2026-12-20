"""Rule-based validation, deliberately independent of the LLM. Every rule returns issues with the
fields it implicates so confidence can be penalised and the review UI can point at the problem."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from app.schemas.invoice import REQUIRED_FIELDS, InvoiceData


GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
GENERIC_TAX_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-\. ]{4,19}$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_char(first14: str) -> str:
    total = 0

    for i, ch in enumerate(first14):
        p = _CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36

    return _CHARS[(36 - total % 36) % 36]


def valid_gstin(value: str) -> bool:
    v = value.strip().upper()

    return (
        bool(GSTIN_RE.match(v))
        and gstin_check_char(v[:14]) == v[14]
    )


def valid_tax_id(value: str) -> bool:
    v = value.strip().upper()

    # Looks like an Indian GSTIN -> perform strict GSTIN validation
    if re.match(r"^\d{2}[A-Z]{5}", v) and len(v) == 15:
        return valid_gstin(v)

    return bool(GENERIC_TAX_ID_RE.match(v))


@dataclass
class Issue:
    code: str
    message: str
    fields: list[str] = field(default_factory=list)


@dataclass
class ValidationResult:
    issues: list[Issue] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.issues

    @property
    def implicated_fields(self) -> set[str]:
        return {
            f
            for issue in self.issues
            for f in issue.fields
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": [vars(issue) for issue in self.issues],
        }


def _close(
    a: Decimal,
    b: Decimal,
    tol: Decimal,
) -> bool:
    return abs(a - b) <= tol


def validate_invoice(
    inv: InvoiceData,
    today: date | None = None,
    tolerance: Decimal | float = Decimal("0.02"),
) -> ValidationResult:

    tol = Decimal(str(tolerance))
    today = today or date.today()

    res = ValidationResult()

    def add(
        code: str,
        msg: str,
        fields=(),
    ):
        res.issues.append(
            Issue(
                code,
                msg,
                list(fields),
            )
        )

    # ============================================================
    # 1. REQUIRED FIELDS
    # ============================================================

    for name in REQUIRED_FIELDS:
        value = getattr(inv, name)

        if value in (None, "", []):
            add(
                "missing_field",
                f"Required field '{name}' is missing",
                [name],
            )

    # ============================================================
    # 2. LINE ITEM ARITHMETIC
    # qty * unit_price == amount
    # ============================================================

    for idx, li in enumerate(inv.line_items, 1):

        if li.amount is None:
            add(
                "line_item_missing_amount",
                f"Line item {idx} has no amount",
                ["line_items"],
            )

        elif (
            li.quantity is not None
            and li.unit_price is not None
        ):

            expected_amount = (
                li.quantity * li.unit_price
            )

            allowed_tolerance = max(
                tol,
                li.amount * Decimal("0.005"),
            )

            if not _close(
                expected_amount,
                li.amount,
                allowed_tolerance,
            ):
                add(
                    "line_item_math",
                    f"Line item {idx}: "
                    f"{li.quantity} x {li.unit_price} "
                    f"!= {li.amount}",
                    ["line_items"],
                )

    # ============================================================
    # Calculate line item total
    # ============================================================

    amounts = [
        li.amount
        for li in inv.line_items
        if li.amount is not None
    ]

    items_sum = (
        sum(amounts, Decimal(0))
        if amounts
        else None
    )

    # ============================================================
    # 3. LINE ITEMS -> SUBTOTAL
    # ============================================================

    if (
        items_sum is not None
        and inv.subtotal is not None
        and not _close(
            items_sum,
            inv.subtotal,
            tol,
        )
    ):
        add(
            "subtotal_mismatch",
            f"Line items sum to {items_sum} "
            f"but subtotal is {inv.subtotal}",
            ["line_items", "subtotal"],
        )

    # ============================================================
    # Base amount for tax/total calculations
    # ============================================================

    base = (
        inv.subtotal
        if inv.subtotal is not None
        else items_sum
    )

    # ============================================================
    # 4. SUBTOTAL + TAX == TOTAL
    # ============================================================

    if (
        base is not None
        and inv.total is not None
    ):

        tax_amt = (
            inv.tax.amount
            if inv.tax.amount is not None
            else Decimal(0)
        )

        calculated_total = base + tax_amt

        if not _close(
            calculated_total,
            inv.total,
            tol,
        ):
            add(
                "total_mismatch",
                f"{base} + tax {tax_amt} = "
                f"{calculated_total}, "
                f"but total is {inv.total}",
                ["subtotal", "tax", "total"],
            )

    # ============================================================
    # 5. TAX RATE CONSISTENCY
    #
    # Important:
    # Indian GST invoices may contain:
    #
    # CGST 9%  = ₹3,420
    # SGST 9%  = ₹3,420
    # -------------------
    # Total tax = ₹6,840
    #
    # Extractor stores:
    # tax.rate   = 9
    # tax.amount = 6840
    #
    # Therefore a single 9% calculation would incorrectly expect
    # ₹3,420. We support the common CGST + SGST case here.
    # ============================================================

    if (
        inv.tax.rate is not None
        and inv.tax.amount is not None
        and base is not None
    ):

        single_rate_expected = (
            base
            * inv.tax.rate
            / Decimal(100)
        )

        # Check normal single-tax case first.
        if _close(
            single_rate_expected,
            inv.tax.amount,
            max(
                tol,
                inv.tax.amount * Decimal("0.01"),
            ),
        ):
            pass

        else:
            # Check combined CGST + SGST case.
            combined_rate = (
                inv.tax.rate * Decimal(2)
            )

            combined_expected = (
                base
                * combined_rate
                / Decimal(100)
            )

            if not _close(
                combined_expected,
                inv.tax.amount,
                max(
                    tol,
                    inv.tax.amount * Decimal("0.01"),
                ),
            ):
                add(
                    "tax_rate_mismatch",
                    f"{inv.tax.rate}% of {base} "
                    f"is {single_rate_expected:.2f}, "
                    f"and combined {combined_rate}% "
                    f"is {combined_expected:.2f}, "
                    f"but tax is {inv.tax.amount}",
                    ["tax", "subtotal"],
                )

    # ============================================================
    # 6. DATE SANITY
    # ============================================================

    if inv.invoice_date is not None:

        if inv.invoice_date > today:
            add(
                "future_date",
                f"Invoice date {inv.invoice_date} "
                f"is in the future",
                ["invoice_date"],
            )

        elif inv.invoice_date.year < 2000:
            add(
                "implausible_date",
                f"Invoice date {inv.invoice_date} "
                f"is implausibly old",
                ["invoice_date"],
            )

    # ============================================================
    # 7. TAX ID / GSTIN VALIDATION
    # ============================================================

    if (
        inv.tax.tax_id
        and not valid_tax_id(inv.tax.tax_id)
    ):
        add(
            "invalid_tax_id",
            f"Tax ID '{inv.tax.tax_id}' "
            f"has an invalid format or checksum",
            ["tax_id"],
        )

    # ============================================================
    # 8. NUMERIC SANITY
    # ============================================================

    if (
        inv.total is not None
        and inv.total <= 0
    ):
        add(
            "non_positive_total",
            "Total must be greater than zero",
            ["total"],
        )

    # ============================================================
    # 9. CURRENCY VALIDATION
    # ============================================================

    if (
        inv.currency
        and not re.fullmatch(
            r"[A-Z]{3}",
            inv.currency,
        )
    ):
        add(
            "bad_currency",
            f"Currency '{inv.currency}' "
            f"is not an ISO 4217 code",
            ["currency"],
        )

    return res