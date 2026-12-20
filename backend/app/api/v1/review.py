from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import protected
from app.core.metrics import REVIEW_ACTIONS
from app.db.models import ReviewQueue
from app.db.session import get_db
from app.schemas.document import ExtractionOut
from app.schemas.review import ApproveRequest, RejectRequest, ReviewItemOut
from app.services import review_service as svc

router = APIRouter(prefix="/review", dependencies=protected)


def _out(item: ReviewQueue, with_extraction: bool = False) -> ReviewItemOut:
    ext = item.extraction
    return ReviewItemOut(id=item.id, extraction_id=ext.id, document_id=ext.document_id, filename=ext.document.filename,
                         status=item.status, reasons=item.reasons or [], created_at=item.created_at,
                         extraction=ExtractionOut.model_validate(ext) if with_extraction else None)


@router.get("/queue", response_model=list[ReviewItemOut])
def queue(status: str = "pending", limit: int = 100, db: Session = Depends(get_db)):
    rows = db.scalars(select(ReviewQueue).where(ReviewQueue.status == status).order_by(ReviewQueue.id).limit(min(limit, 500))).all()
    return [_out(r) for r in rows]


@router.get("/{review_id}", response_model=ReviewItemOut)
def get_item(review_id: int, db: Session = Depends(get_db)):
    item = db.get(ReviewQueue, review_id)
    if not item:
        raise HTTPException(404, "Review item not found")
    return _out(item, True)


@router.post("/{review_id}/approve")
def approve(review_id: int, body: ApproveRequest, db: Session = Depends(get_db)) -> dict:
    try:
        rec = svc.approve(db, review_id, body.reviewer, body.data)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except svc.ReviewStateError as exc:
        raise HTTPException(409, str(exc)) from exc
    except svc.InvalidRecordError as exc:      # edits are re-validated; invalid data is never saved
        raise HTTPException(422, {"message": "Record still fails validation", **exc.result.to_dict()}) from exc
    REVIEW_ACTIONS.labels("approve").inc()
    return {"status": "approved", "record_id": rec.id}


@router.post("/{review_id}/reject")
def reject(review_id: int, body: RejectRequest, db: Session = Depends(get_db)) -> dict:
    try:
        svc.reject(db, review_id, body.reviewer, body.reason)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except svc.ReviewStateError as exc:
        raise HTTPException(409, str(exc)) from exc
    REVIEW_ACTIONS.labels("reject").inc()
    return {"status": "rejected"}
