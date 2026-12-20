# Extraction evaluation

Dataset: `synthetic` (40 documents, 6 scanned images, 8 with injected defects). Engine: `heuristic`.

| Field | Accuracy |
|---|---|
| vendor | 100.0% |
| invoice_number | 100.0% |
| invoice_date | 100.0% |
| subtotal | 100.0% |
| tax_amount | 100.0% |
| total | 100.0% |
| currency | 100.0% |
| tax_id | 97.5% |
| line_items | 100.0% |
| **Overall (field level)** | **99.7%** |

| Metric | Value |
|---|---|
| Accuracy, PDFs with text layer | 100.0% |
| Accuracy, scanned images (Tesseract) | 98.2% |
| Auto-approved | 72.5% |
| Sent to review | 27.5% |
| Field accuracy among auto-approved | 100.0% |
| Validation failures caught | 8/8 (100.0%) |
| **Invalid records saved without review** | **0** |
| Confidence calibration (ECE) | 0.0767 |
| Latency mean / p95 | 438.7 ms / 2843.5 ms |

## Per-document outcome

| File | Scan | Decision | All fields correct | Injected defect |
|---|---|---|---|---|
| doc_000.pdf |  | auto_approved | yes |  |
| doc_001.pdf |  | auto_approved | yes |  |
| doc_002.pdf |  | auto_approved | yes |  |
| doc_003.jpg | yes | auto_approved | yes |  |
| doc_004.pdf |  | auto_approved | yes |  |
| doc_005.pdf |  | auto_approved | yes |  |
| doc_006.pdf |  | auto_approved | yes |  |
| doc_007.pdf |  | auto_approved | yes |  |
| doc_008.pdf |  | auto_approved | yes |  |
| doc_009.pdf |  | auto_approved | yes |  |
| doc_010.jpg | yes | auto_approved | yes |  |
| doc_011.pdf |  | auto_approved | yes |  |
| doc_012.pdf |  | auto_approved | yes |  |
| doc_013.pdf |  | auto_approved | yes |  |
| doc_014.pdf |  | auto_approved | yes |  |
| doc_015.pdf |  | auto_approved | yes |  |
| doc_016.pdf |  | auto_approved | yes |  |
| doc_017.jpg | yes | needs_review | yes |  |
| doc_018.pdf |  | auto_approved | yes |  |
| doc_019.pdf |  | auto_approved | yes |  |
| doc_020.pdf |  | auto_approved | yes |  |
| doc_021.pdf |  | auto_approved | yes |  |
| doc_022.pdf |  | auto_approved | yes |  |
| doc_023.pdf |  | auto_approved | yes |  |
| doc_024.jpg | yes | needs_review | yes |  |
| doc_025.pdf |  | auto_approved | yes |  |
| doc_026.pdf |  | auto_approved | yes |  |
| doc_027.pdf |  | auto_approved | yes |  |
| doc_028.pdf |  | auto_approved | yes |  |
| doc_029.pdf |  | auto_approved | yes |  |
| doc_030.pdf |  | auto_approved | yes |  |
| doc_031.jpg | yes | needs_review | yes |  |
| doc_032.pdf |  | needs_review | yes | total_mismatch |
| doc_033.pdf |  | needs_review | yes | subtotal_mismatch |
| doc_034.pdf |  | needs_review | yes | bad_gstin |
| doc_035.pdf |  | needs_review | yes | future_date |
| doc_036.pdf |  | needs_review | yes | total_mismatch |
| doc_037.pdf |  | needs_review | yes | subtotal_mismatch |
| doc_038.jpg | yes | needs_review | no | bad_gstin |
| doc_039.pdf |  | needs_review | yes | future_date |