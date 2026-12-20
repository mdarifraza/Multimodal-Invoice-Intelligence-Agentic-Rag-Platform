"""Generate a reproducible synthetic invoice dataset (PDF with text layer + scanned JPEGs + injected defects)
and its ground truth. Use it for smoke tests / CI. For the real evaluation drop SROIE / CORD / Kaggle invoices
and your own redacted bills into evaluation/datasets/real/ with a ground_truth.json in the same schema."""
from __future__ import annotations

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from src.validators.rules import gstin_check_char  # noqa: E402

OUT = Path(__file__).parent / "datasets" / "synthetic"
VENDORS = [
    ("Sharma Traders Pvt Ltd", "INR", "27"), ("Lakshmi Office Supplies", "INR", "36"), ("Gupta Electronics", "INR", "07"),
    ("Patel Packaging Works", "INR", "24"), ("Hyderabad Fresh Mart", "INR", "36"), ("Blue Nile Trading LLC", "AED", None),
    ("Acme Cloud Services Inc", "USD", None), ("Northwind Stationers Ltd", "GBP", None),
]
ITEMS = ["A4 Paper Ream", "Ball Pen Box", "Laptop Stand", "USB Cable", "Printer Toner", "Desk Lamp", "Notebook Pack", "Wireless Mouse",
         "HDMI Adapter", "Cloud Hosting Plan", "Packing Tape", "Keyboard", "Monitor Arm", "Whiteboard Marker", "File Folder"]
CUR_PREFIX = {"INR": "Rs. ", "USD": "$", "AED": "AED ", "GBP": "GBP "}


def make_gstin(state: str, rng: random.Random) -> str:
    pan = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5)) + f"{rng.randint(1000, 9999)}" + rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ")
    body = f"{state}{pan}{rng.randint(1, 9)}Z"
    return body + gstin_check_char(body)


def money(v: float) -> str:
    return f"{v:,.2f}"


def build(i: int, rng: random.Random) -> tuple[list[str], dict]:
    vendor, cur, state = VENDORS[i % len(VENDORS)] if i < 8 else rng.choice(VENDORS)
    d = date(2025, 1, 5) + timedelta(days=rng.randint(0, 320))
    number = rng.choice([f"INV-2025-{1000 + i:04d}", f"BL/{rng.randint(10, 99)}/{2000 + i}", f"{rng.choice(['TX', 'RC', 'SI'])}-{rng.randint(10000, 99999)}"])
    n_items = rng.randint(1, 4)
    items = []
    for desc in rng.sample(ITEMS, n_items):
        q, p = rng.randint(1, 6), rng.choice([45, 80, 120, 250, 499, 850, 1200, 2400])
        items.append({"description": desc, "quantity": q, "unit_price": float(p), "amount": float(q * p)})
    subtotal = sum(x["amount"] for x in items)
    rate = rng.choice([0, 5, 12, 18]) if cur != "USD" else rng.choice([0, 8])
    tax = round(subtotal * rate / 100, 2)
    total = round(subtotal + tax, 2)
    tax_id = None
    if cur == "INR":
        tax_id, tax_label = make_gstin(state, rng), "GSTIN"
    elif cur == "AED":
        tax_id, tax_label = f"1002{rng.randint(10000000, 99999999)}003", "TRN"
    else:
        tax_id, tax_label = f"{rng.randint(10, 99)}-{rng.randint(1000000, 9999999)}", "Tax ID"
    defect = None
    if i >= 32:                                           # last 8 docs carry an injected defect
        defect = ["total_mismatch", "subtotal_mismatch", "bad_gstin" if cur == "INR" else "total_mismatch", "future_date"][i % 4]
    p_sub, p_total, p_date, p_tid = subtotal, total, d, tax_id
    if defect == "total_mismatch":
        p_total = round(total + rng.choice([50, 120, 340]), 2)
    elif defect == "subtotal_mismatch":
        p_sub = subtotal + 75.0
    elif defect == "bad_gstin":
        p_tid = tax_id[:-1] + ("A" if tax_id[-1] != "A" else "B")
    elif defect == "future_date":
        p_date = date(2031, d.month, min(d.day, 28))
    fmt = rng.choice(["%d/%m/%Y", "%d %b %Y", "%Y-%m-%d", "%d-%m-%Y"])
    pre = CUR_PREFIX[cur]
    lines = [vendor, f"{tax_label}: {p_tid}", "TAX INVOICE", f"Invoice No: {number}", f"Invoice Date: {p_date.strftime(fmt)}", "",
             "Description Qty Rate Amount"]
    lines += [f"{x['description']} {x['quantity']} {money(x['unit_price'])} {money(x['amount'])}" for x in items]
    lines += ["", f"Subtotal {pre}{money(p_sub)}"]
    if rate:
        lines.append(f"{'GST' if cur == 'INR' else 'VAT'} {rate}% {pre}{money(tax)}")
    lines.append(f"Total {pre}{money(p_total)}")
    gt = {"vendor": vendor, "invoice_number": number, "invoice_date": p_date.isoformat(), "subtotal": p_sub,
          "tax_amount": tax if rate else None, "total": p_total, "currency": cur, "tax_id": p_tid, "n_line_items": n_items}
    return lines, {"fields": gt, "line_items": items, "expected_valid": defect is None, "defect": defect}


def render_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 70
    for k, ln in enumerate(lines):
        page.insert_text((50, y), ln, fontsize=16 if k == 0 else 11, fontname="helv")
        y += 28 if k == 0 else 20
    return doc.tobytes()


def render_scan(pdf: bytes, rng: random.Random) -> bytes:
    """Rasterize and degrade a PDF so it has no text layer: slight rotation + noise + blur (exercises Tesseract)."""
    page = pymupdf.open(stream=pdf, filetype="pdf")[0]
    pix = page.get_pixmap(dpi=200)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).rotate(rng.uniform(-1.2, 1.2), fillcolor=(255, 255, 255), expand=False)
    arr = np.asarray(img).astype(np.int16) + np.random.default_rng(rng.randint(0, 9999)).normal(0, 6, (img.height, img.width, 3)).astype(np.int16)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    import io
    buf = io.BytesIO(); img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def main(n: int = 40, seed: int = 7) -> None:
    rng = random.Random(seed)
    OUT.mkdir(parents=True, exist_ok=True)
    truth = []
    for i in range(n):
        lines, gt = build(i, rng)
        pdf = render_pdf(lines)
        scan = i % 7 == 3                                  # ~6 scanned images with no text layer
        name = f"doc_{i:03d}." + ("jpg" if scan else "pdf")
        (OUT / name).write_bytes(render_scan(pdf, rng) if scan else pdf)
        truth.append({"file": name, "scanned": scan, **gt})
    (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"wrote {n} documents ({sum(t['scanned'] for t in truth)} scans, {sum(not t['expected_valid'] for t in truth)} with injected defects) to {OUT}")


if __name__ == "__main__":
    main()
