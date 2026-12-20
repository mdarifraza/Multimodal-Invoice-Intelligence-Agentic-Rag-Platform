from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Response
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import protected
from app.db.models import ApprovedRecord
from app.db.session import get_db

router = APIRouter(dependencies=protected)
COLS = ["invoice_number", "vendor", "invoice_date", "subtotal", "tax_amount", "total", "currency", "approved_by"]


@router.get("/export")
def export(format: str = "csv", db: Session = Depends(get_db)) -> Response:
    rows = db.scalars(select(ApprovedRecord).order_by(ApprovedRecord.invoice_date)).all()
    if format == "xlsx":
        wb = Workbook(); ws = wb.active; ws.title = "Approved invoices"; ws.append(COLS)
        for r in rows:
            ws.append([str(getattr(r, c)) if c == "invoice_date" else (float(getattr(r, c)) if c in ("subtotal", "tax_amount", "total") and getattr(r, c) is not None else getattr(r, c)) for c in COLS])
        buf = io.BytesIO(); wb.save(buf)
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=approved_invoices.xlsx"})
    out = io.StringIO()
    w = csv.writer(out)
    if format == "csv":
        w.writerow(COLS)
        for r in rows:
            w.writerow([getattr(r, c) for c in COLS])
    elif format == "tally":      # simple purchase-voucher layout that Tally's CSV import mapping can consume
        w.writerow(["Date", "Voucher Type", "Voucher No", "Party Ledger", "Amount", "Tax", "Narration"])
        for r in rows:
            w.writerow([r.invoice_date.strftime("%d-%m-%Y"), "Purchase", r.invoice_number, r.vendor, r.total, r.tax_amount or 0,
                        f"Imported from Invoice Intelligence ({r.currency})"])
    else:
        raise HTTPException(400, "format must be csv, xlsx or tally")
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=approved_invoices_{format}.csv"})
