"""Field-level extraction evaluation + the 'no invalid record saved without review' check.
Usage: python evaluation/extraction_eval.py [--dataset DIR] [--min-accuracy 0.9] [--out evaluation/reports]"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from common import DEFAULT_DATASET, ece, load_truth, norm, num_eq, setup_env

FIELDS = ["vendor", "invoice_number", "invoice_date", "subtotal", "tax_amount", "total", "currency", "tax_id", "line_items"]


def compare(inv, gt: dict, items: list[dict]) -> dict[str, bool]:  # noqa: ANN001
    f = gt
    got_items = sorted(float(li.amount) for li in inv.line_items if li.amount is not None)
    return {
        "vendor": norm(inv.vendor or "") == norm(f["vendor"]),
        "invoice_number": (inv.invoice_number or "") == f["invoice_number"],
        "invoice_date": str(inv.invoice_date) == f["invoice_date"],
        "subtotal": num_eq(inv.subtotal, f["subtotal"]),
        "tax_amount": num_eq(inv.tax.amount, f["tax_amount"]),
        "total": num_eq(inv.total, f["total"]),
        "currency": (inv.currency or "") == f["currency"],
        "tax_id": (inv.tax.tax_id or "") == (f["tax_id"] or ""),
        "line_items": got_items == sorted(float(i["amount"]) for i in items),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "reports")
    ap.add_argument("--min-accuracy", type=float, default=0.0)
    args = ap.parse_args()

    settings, _, _ = setup_env()
    from app.services.pipeline import run_pipeline
    truth = load_truth(args.dataset)
    per_field = {f: [0, 0] for f in FIELDS}
    rows, calib, lat = [], [], []
    caught = missed = auto = review = 0
    auto_field_ok = auto_field_total = 0
    by_kind = {"pdf": [0, 0], "scan": [0, 0]}

    for t in truth:
        t0 = time.perf_counter()
        res = run_pipeline((args.dataset / t["file"]).read_bytes(), t["file"], settings)
        lat.append((time.perf_counter() - t0) * 1000)
        ok = compare(res.invoice, t["fields"], t["line_items"])
        for f, v in ok.items():
            per_field[f][0] += v; per_field[f][1] += 1
            by_kind["scan" if t["scanned"] else "pdf"][0] += v; by_kind["scan" if t["scanned"] else "pdf"][1] += 1
        for f, c in res.invoice.field_confidence.items():
            key = {"tax": "tax_amount"}.get(f, f)
            if key in ok:
                calib.append((c, ok[key]))
        if res.decision.auto:
            auto += 1; auto_field_ok += sum(ok.values()); auto_field_total += len(ok)
        else:
            review += 1
        if not t["expected_valid"]:
            caught += (not res.decision.auto); missed += res.decision.auto
        rows.append((t["file"], t["scanned"], res.decision.status, all(ok.values()), t["defect"]))

    n = len(truth)
    overall = sum(a for a, _ in per_field.values()) / sum(b for _, b in per_field.values())
    defects = caught + missed
    report = {
        "documents": n, "overall_field_accuracy": round(overall, 4),
        "per_field_accuracy": {f: round(a / b, 4) for f, (a, b) in per_field.items()},
        "accuracy_pdf_text_layer": round(by_kind["pdf"][0] / max(by_kind["pdf"][1], 1), 4),
        "accuracy_scanned_ocr": round(by_kind["scan"][0] / max(by_kind["scan"][1], 1), 4),
        "auto_approved_pct": round(100 * auto / n, 1), "sent_to_review_pct": round(100 * review / n, 1),
        "field_accuracy_of_auto_approved": round(auto_field_ok / max(auto_field_total, 1), 4),
        "injected_defects": defects, "defects_caught": caught, "validation_failures_caught_pct": round(100 * caught / max(defects, 1), 1),
        "invalid_records_auto_saved": missed, "ece": round(ece(calib), 4),
        "latency_ms_mean": round(statistics.mean(lat), 1), "latency_ms_p95": round(sorted(lat)[int(0.95 * (len(lat) - 1))], 1),
        "engine": settings.llm_provider,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "extraction_report.json").write_text(json.dumps(report, indent=2))
    md = [f"# Extraction evaluation\n", f"Dataset: `{args.dataset.name}` ({n} documents, {sum(t['scanned'] for t in truth)} scanned images, "
          f"{defects} with injected defects). Engine: `{settings.llm_provider}`.\n",
          "| Field | Accuracy |", "|---|---|", *[f"| {f} | {a / b:.1%} |" for f, (a, b) in per_field.items()],
          f"| **Overall (field level)** | **{overall:.1%}** |\n",
          "| Metric | Value |", "|---|---|",
          f"| Accuracy, PDFs with text layer | {report['accuracy_pdf_text_layer']:.1%} |", f"| Accuracy, scanned images (Tesseract) | {report['accuracy_scanned_ocr']:.1%} |",
          f"| Auto-approved | {report['auto_approved_pct']}% |", f"| Sent to review | {report['sent_to_review_pct']}% |",
          f"| Field accuracy among auto-approved | {report['field_accuracy_of_auto_approved']:.1%} |",
          f"| Validation failures caught | {caught}/{defects} ({report['validation_failures_caught_pct']}%) |",
          f"| **Invalid records saved without review** | **{missed}** |", f"| Confidence calibration (ECE) | {report['ece']} |",
          f"| Latency mean / p95 | {report['latency_ms_mean']} ms / {report['latency_ms_p95']} ms |\n",
          "## Per-document outcome\n", "| File | Scan | Decision | All fields correct | Injected defect |", "|---|---|---|---|---|",
          *[f"| {f} | {'yes' if s else ''} | {d} | {'yes' if ok else 'no'} | {df or ''} |" for f, s, d, ok, df in rows]]
    (args.out / "extraction_report.md").write_text("\n".join(md))
    print(json.dumps(report, indent=2))
    if missed or overall < args.min_accuracy:
        print(f"GATE FAILED: invalid auto-saved={missed}, accuracy={overall:.3f} (min {args.min_accuracy})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
