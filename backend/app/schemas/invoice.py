"""Strict extraction schema (Pydantic v2). Money is Decimal, bounding boxes are normalized 0..1."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

REQUIRED_FIELDS = ("vendor", "invoice_number", "invoice_date", "line_items", "total")
SCORED_FIELDS = ("vendor", "invoice_number", "invoice_date", "line_items", "subtotal", "tax", "tax_id", "total", "currency")

_DATE_FORMATS = (
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y",
    "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d", "%d-%b-%Y", "%d-%b-%y",
)


def parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("Sept", "Sep")
    for fmt in _DATE_FORMATS:       # day-first on purpose: Indian invoices
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unparseable date: {value!r}")


def parse_amount(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = re.sub(r"[^\d.,\-]", "", str(value)).strip(".,")
    if not text or text in {"-", ".", ","}:
        return None
    if "," in text and "." in text:
        text = text.replace(",", "")
    elif "," in text:
        # "1,180" thousands vs "12,50" decimal comma
        text = text.replace(",", "") if re.search(r",\d{3}(?!\d)", text) else text.replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"unparseable amount: {value!r}") from exc


class BBox(BaseModel):
    page: int = 0
    x0: float
    y0: float
    x1: float
    y1: float


class _Money(BaseModel):
    model_config = ConfigDict(extra="ignore")


class LineItem(_Money):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None

    @field_validator("quantity", "unit_price", "amount", mode="before")
    @classmethod
    def _amt(cls, v: Any) -> Decimal | None:
        return parse_amount(v)


class TaxInfo(_Money):
    amount: Decimal | None = None
    rate: Decimal | None = None          # percent, e.g. 18
    tax_id: str | None = None            # GSTIN / VAT number

    @field_validator("amount", "rate", mode="before")
    @classmethod
    def _amt(cls, v: Any) -> Decimal | None:
        return parse_amount(v)


class InvoiceData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    vendor: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Decimal | None = None
    tax: TaxInfo = Field(default_factory=TaxInfo)
    total: Decimal | None = None
    currency: str | None = None

    # Filled by the pipeline, not by the model:
    llm_confidence: dict[str, float] = Field(default_factory=dict)     # raw self-reported confidence
    field_confidence: dict[str, float] = Field(default_factory=dict)   # final calibrated confidence
    provenance: dict[str, list[BBox]] = Field(default_factory=dict)    # where each value was found

    @field_validator("subtotal", "total", mode="before")
    @classmethod
    def _amt(cls, v: Any) -> Decimal | None:
        return parse_amount(v)

    @field_validator("invoice_date", mode="before")
    @classmethod
    def _date(cls, v: Any) -> date | None:
        return parse_date(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _cur(cls, v: Any) -> str | None:
        return str(v).strip().upper() if v else None

    @field_validator("tax", mode="before")
    @classmethod
    def _tax(cls, v: Any) -> Any:
        return TaxInfo() if v is None else v

    def present_fields(self) -> list[str]:
        """Names of scored fields that actually hold a value."""
        out = []
        if self.vendor: out.append("vendor")
        if self.invoice_number: out.append("invoice_number")
        if self.invoice_date: out.append("invoice_date")
        if self.line_items: out.append("line_items")
        if self.subtotal is not None: out.append("subtotal")
        if self.tax.amount is not None or self.tax.rate is not None: out.append("tax")
        if self.tax.tax_id: out.append("tax_id")
        if self.total is not None: out.append("total")
        if self.currency: out.append("currency")
        return out
