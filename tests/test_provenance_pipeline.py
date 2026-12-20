import shutil

import pytest

from app.services.pipeline import run_pipeline
from src.ingestion import load_document
from src.ocr import run_ocr
from src.provenance import locate_fields
from src.extractor import heuristic_extract
from src.ocr import words_to_text


def test_every_value_is_grounded_with_a_bbox(good_pdf):
    words = run_ocr(load_document(good_pdf))
    inv = heuristic_extract(words_to_text(words))
    matches = locate_fields(inv, words)
    for f in ("vendor", "invoice_number", "invoice_date", "subtotal", "total", "tax", "tax_id", "line_items", "currency"):
        assert matches[f].boxes, f"{f} has no provenance"
        for b in matches[f].boxes:
            assert 0 <= b.x0 < b.x1 <= 1 and 0 <= b.y0 < b.y1 <= 1
    total_box, sub_box = matches["total"].boxes[0], matches["subtotal"].boxes[0]
    assert total_box.y0 > sub_box.y0                  # grand total sits below subtotal


def test_value_not_on_page_is_not_grounded(good_pdf):
    words = run_ocr(load_document(good_pdf))
    inv = heuristic_extract(words_to_text(words))
    inv.total = 999999
    assert not locate_fields(inv, words)["total"].boxes


def test_pipeline_auto_approves_clean_invoice(good_pdf, env):
    res = run_pipeline(good_pdf, "a.pdf", env)
    assert res.validation.passed and res.decision.auto
    assert res.invoice.provenance["total"]
    assert all(c >= 0.85 for c in res.invoice.field_confidence.values())


def test_pipeline_routes_inconsistent_invoice_to_review(bad_total_pdf, env):
    res = run_pipeline(bad_total_pdf, "b.pdf", env)
    assert not res.decision.auto
    assert "validation:total_mismatch" in res.decision.reasons


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
def test_scanned_image_goes_through_tesseract(env):
    from evaluation.make_synthetic_dataset import render_scan
    import random
    from conftest import good_lines
    from evaluation.make_synthetic_dataset import render_pdf
    png = render_scan(render_pdf(good_lines()), random.Random(1))
    res = run_pipeline(png, "scan.png", env)
    assert res.invoice.invoice_number == "INV-2025-0001"
    assert float(res.invoice.total) == 1534.0
