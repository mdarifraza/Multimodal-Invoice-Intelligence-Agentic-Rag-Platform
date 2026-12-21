from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.deps import protected
from app.db.models import ApprovedRecord, Document, ReviewQueue
from app.db.session import get_db

router = APIRouter(prefix="/analytics", dependencies=protected)


@router.get("/summary")
def summary(db: Session = Depends(get_db)) -> dict:
    by_status: dict[str, int] = {status: count for status, count in db.execute(select(Document.status, func.count()).group_by(Document.status)).all()}
    total_docs = sum(by_status.values())
    auto = by_status.get("auto_approved", 0)
    by_vendor = [{"vendor": v, "currency": c, "total": float(t), "invoices": n}
                 for v, c, t, n in db.execute(select(ApprovedRecord.vendor, ApprovedRecord.currency, func.sum(ApprovedRecord.total), func.count())
                                              .group_by(ApprovedRecord.vendor, ApprovedRecord.currency).order_by(func.sum(ApprovedRecord.total).desc()).limit(20))]
    by_month = [{"month": m, "currency": c, "total": float(t)}
                for m, c, t in db.execute(select(ApprovedRecord.invoice_month, ApprovedRecord.currency, func.sum(ApprovedRecord.total))
                                          .group_by(ApprovedRecord.invoice_month, ApprovedRecord.currency).order_by(ApprovedRecord.invoice_month))]
    pending = db.scalar(select(func.count()).select_from(ReviewQueue).where(ReviewQueue.status == "pending")) or 0
    return {"documents": total_docs, "by_status": by_status, "auto_approval_rate": round(auto / total_docs, 3) if total_docs else 0.0,
            "pending_review": pending, "by_vendor": by_vendor, "by_month": by_month}
