"""The 'Done when' guarantee: no invalid record is ever saved without review."""
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.db.models import ApprovedRecord, ReviewQueue
from app.schemas.invoice import InvoiceData
from app.services import review_service as svc
from app.services.review_service import InvalidRecordError, process_and_store, save_approved
from test_validators import make

DATASET = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "synthetic"


def _ext(db, pdf, name="x.pdf"):
    doc = process_and_store(db, pdf, name, "application/pdf")
    return doc


def test_database_check_constraint_blocks_unvalidated_rows(db, good_pdf):
    doc = _ext(db, good_pdf)
    with pytest.raises(IntegrityError):               # bypass the ORM entirely: the DB itself refuses
        db.execute(text("""INSERT INTO approved_records (extraction_id, document_id, vendor, invoice_number, invoice_date,
            invoice_month, invoice_year, total, validation_passed, data, approved_by, created_at)
            VALUES (999, :d, 'v', 'n', '2025-01-01', '2025-01', 2025, 1, 0, '{}', 'x', '2025-01-01')"""), {"d": doc.id})
        db.commit()
    db.rollback()


def test_orm_guard_blocks_unvalidated_rows(db, good_pdf):
    doc = _ext(db, good_pdf)
    rec = ApprovedRecord(extraction_id=424242, document_id=doc.id, vendor="v", invoice_number="n", invoice_date=date(2025, 1, 1),
                         invoice_month="2025-01", invoice_year=2025, total=Decimal(1), data={}, validation_passed=False)
    db.add(rec)
    with pytest.raises(ValueError):
        db.flush()
    db.rollback()


def test_save_approved_revalidates_and_refuses(db, good_pdf):
    doc = _ext(db, good_pdf)
    ext = doc.extractions[0]
    with pytest.raises(InvalidRecordError):
        save_approved(db, ext, make(total=1), "tester")
    assert db.scalar(select(ApprovedRecord).where(ApprovedRecord.total == 1)) is None


def test_inconsistent_invoice_is_queued_not_saved(db, bad_total_pdf):
    doc = _ext(db, bad_total_pdf)
    assert doc.status == "needs_review"
    assert db.scalars(select(ApprovedRecord)).all() == []
    assert db.scalars(select(ReviewQueue)).one().status == "pending"


def test_approving_without_fixing_is_blocked_then_fix_is_saved(db, bad_total_pdf):
    _ext(db, bad_total_pdf)
    item = db.scalars(select(ReviewQueue)).one()
    with pytest.raises(InvalidRecordError):
        svc.approve(db, item.id, "alice")                          # approve as-is -> still invalid -> refused
    assert db.scalars(select(ApprovedRecord)).all() == []
    fixed = InvoiceData.model_validate(item.extraction.data)
    fixed.total = Decimal("1534.00")
    rec = svc.approve(db, item.id, "alice", fixed)                  # reviewer corrects the total -> re-validated -> saved
    assert rec.validation_passed and float(rec.total) == 1534.0
    db.refresh(item)
    assert item.status == "approved"
    with pytest.raises(svc.ReviewStateError):
        svc.approve(db, item.id, "alice", fixed)                    # cannot approve twice


def test_every_defective_document_in_dataset_is_held_for_review(db):
    truth = json.loads((DATASET / "ground_truth.json").read_text())
    defective = [t for t in truth if not t["expected_valid"]]
    assert len(defective) >= 8
    for t in defective:
        process_and_store(db, (DATASET / t["file"]).read_bytes(), t["file"], "application/octet-stream")
    assert db.scalars(select(ApprovedRecord)).all() == []
    assert len(db.scalars(select(ReviewQueue)).all()) == len(defective)
