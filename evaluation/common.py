"""Shared helpers for the evaluation suite: isolated environment, golden-set generation, retrieval metrics."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
DEFAULT_DATASET = Path(__file__).parent / "datasets" / "synthetic"


def setup_env(tmp: str | None = None):  # noqa: ANN201
    """Point the app at a throw-away SQLite DB + upload dir and return (settings, session_factory, engine)."""
    tmp = tmp or tempfile.mkdtemp(prefix="invoice_eval_")
    os.environ.update(DATA_DIR=f"{tmp}/data", DATABASE_URL=f"sqlite:///{tmp}/eval.db", APP_ENV="dev")
    from app.core.config import get_settings
    from app.db import session
    get_settings.cache_clear()
    session.configure()
    session.init_db()
    return get_settings(), session.session_factory(), session.get_engine()


def load_truth(dataset: Path) -> list[dict]:
    return json.loads((dataset / "ground_truth.json").read_text())


def norm(s: object) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def num_eq(a, b, tol: float = 0.005) -> bool:  # noqa: ANN001
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol


def ndcg_at_k(rank: int | None, k: int) -> float:
    return 1.0 / math.log2(rank + 1) if rank and rank <= k else 0.0


def ece(pairs: list[tuple[float, bool]], bins: int = 10) -> float:
    """Expected Calibration Error over (confidence, was_correct) pairs."""
    if not pairs:
        return 0.0
    total, err = len(pairs), 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        grp = [(c, ok) for c, ok in pairs if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if grp:
            err += len(grp) / total * abs(sum(ok for _, ok in grp) / len(grp) - sum(c for c, _ in grp) / len(grp))
    return err


def build_golden_set(db, truth: list[dict]) -> list[dict]:
    """Golden Q&A over the records that actually reached approved_records (what the RAG layer can see)."""
    from sqlalchemy import select
    from app.db.models import ApprovedRecord
    recs = db.scalars(select(ApprovedRecord)).all()
    by_num = {t["fields"]["invoice_number"]: t for t in truth}
    qs: list[dict] = []
    for r in recs:
        t = by_num[r.invoice_number]["fields"]
        qs += [
            {"type": "factual_total", "q": f"What is the total of invoice {r.invoice_number}?", "doc_id": r.document_id, "expect": f"{t['total']:.2f}"},
            {"type": "factual_vendor", "q": f"Who issued invoice {r.invoice_number}?", "doc_id": r.document_id, "expect": t["vendor"].lower()},
            {"type": "factual_date", "q": f"What is the date of invoice {r.invoice_number}?", "doc_id": r.document_id, "expect": t["invoice_date"]},
        ]
    vendors = sorted({r.vendor for r in recs})
    for v in vendors:
        mine = [r for r in recs if r.vendor == v]
        qs.append({"type": "aggregation_count", "q": f"How many invoices are from {v}?", "expect": str(len(mine))})
        qs.append({"type": "aggregation_sum", "q": f"What is the total amount from {v}?", "expect": f"{sum(float(r.total) for r in mine):.2f}"})
    biggest = max(recs, key=lambda r: float(r.total))
    qs.append({"type": "multi_hop", "q": "Which invoice has the highest total amount and who issued it?", "expect": biggest.invoice_number.lower()})
    cheapest = min(recs, key=lambda r: float(r.total))
    qs.append({"type": "multi_hop", "q": "Which invoice has the lowest total amount?", "expect": cheapest.invoice_number.lower()})
    for i in range(10):
        qs.append({"type": "unanswerable", "q": f"What is the total of invoice ZX-{9000 + i * 37}-QQ?", "expect": None})
    return qs


def answer_correct(q: dict, ans) -> bool:  # noqa: ANN001
    if q["type"] == "unanswerable":
        return not ans.found
    if not ans.found:
        return False
    text = norm(ans.answer.replace(",", ""))
    exp = q["expect"]
    if q["type"] == "aggregation_count":
        return bool(re.search(rf"invoice count: {exp}\b", text))
    return norm(exp) in text


def retrieval_rank(service, question: str, doc_id: int, k: int = 5) -> int | None:
    """Rank of the relevant document among distinct docs returned by search (+ rerank when enabled)."""
    hits = service.search(question, 20, None)
    if service.settings.rag_rerank:
        hits = service.reranker.rerank(question, hits, 20)
    seen: list[int] = []
    for h in hits:
        d = h.chunk.metadata.get("doc_id")
        if d not in seen:
            seen.append(d)
    return seen.index(doc_id) + 1 if doc_id in seen else None
