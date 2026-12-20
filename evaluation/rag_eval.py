"""RAG evaluation on a generated golden set: retrieval (Recall@k, MRR, nDCG), answer accuracy per question type,
abstention on unanswerable questions, citation accuracy and latency. Optional RAGAS judge with --ragas."""
from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from common import DEFAULT_DATASET, answer_correct, build_golden_set, load_truth, ndcg_at_k, retrieval_rank, setup_env


def prepare(dataset: Path, overrides: dict | None = None):  # noqa: ANN201
    settings, factory, engine = setup_env()
    from app.services.review_service import process_and_store
    from rag.service import RagService
    from src.llm import NullProvider
    truth = load_truth(dataset)
    with factory() as db:
        for t in truth:
            process_and_store(db, (dataset / t["file"]).read_bytes(), t["file"], "application/octet-stream", settings)
        golden = build_golden_set(db, truth)
    return settings, factory, engine, golden, RagService, NullProvider


def evaluate(service, golden: list[dict], k: int = 5) -> dict:  # noqa: ANN001
    by_type: dict[str, list[bool]] = defaultdict(list)
    ranks, cite_ok, lat = [], [], []
    for q in golden:
        service.cache and service.cache.clear()
        t0 = time.perf_counter()
        ans = service.ask(q["q"])
        lat.append((time.perf_counter() - t0) * 1000)
        by_type[q["type"]].append(answer_correct(q, ans))
        if q["type"].startswith("factual"):
            ranks.append(retrieval_rank(service, q["q"], q["doc_id"], k))
            cite_ok.append(bool(ans.citations) and ans.citations[0].document_id == q["doc_id"])
    n = max(len(ranks), 1)
    return {
        "questions": len(golden),
        "answer_accuracy": {t: round(sum(v) / len(v), 3) for t, v in by_type.items()},
        "answer_accuracy_overall": round(sum(sum(v) for v in by_type.values()) / len(golden), 3),
        f"recall@{k}": round(sum(1 for r in ranks if r and r <= k) / n, 3),
        "recall@1": round(sum(1 for r in ranks if r == 1) / n, 3),
        "mrr": round(sum(1 / r for r in ranks if r) / n, 3),
        f"ndcg@{k}": round(sum(ndcg_at_k(r, k) for r in ranks) / n, 3),
        "citation_accuracy": round(sum(cite_ok) / max(len(cite_ok), 1), 3),
        "latency_ms_mean": round(statistics.mean(lat), 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "reports")
    ap.add_argument("--ragas", action="store_true", help="also run RAGAS (needs `pip install ragas` and an LLM key)")
    args = ap.parse_args()
    settings, factory, engine, golden, RagService, Null = prepare(args.dataset)
    service = RagService(settings, Null(), engine)
    with factory() as db:
        indexed = service.rebuild(db)
    metrics = evaluate(service, golden)
    metrics["indexed_records"] = indexed
    if args.ragas:
        try:
            import ragas  # noqa: F401
            metrics["ragas"] = "installed: wire your judge LLM in evaluation/rag_eval.py (needs LLM_PROVIDER + LLM_API_KEY)"
        except ImportError:
            metrics["ragas"] = "skipped: ragas is not installed"
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "rag_report.json").write_text(json.dumps(metrics, indent=2))
    acc = metrics["answer_accuracy"]
    md = ["# RAG evaluation\n", f"{metrics['questions']} golden questions over {indexed} approved records (heuristic/extractive mode, no LLM).\n",
          "| Question type | Answer accuracy |", "|---|---|", *[f"| {t} | {a:.1%} |" for t, a in acc.items()],
          f"| **Overall** | **{metrics['answer_accuracy_overall']:.1%}** |\n", "| Retrieval metric (factual questions) | Value |", "|---|---|",
          f"| Recall@1 | {metrics['recall@1']} |", f"| Recall@5 | {metrics['recall@5']} |", f"| MRR | {metrics['mrr']} |", f"| nDCG@5 | {metrics['ndcg@5']} |",
          f"| Citation accuracy (top citation is the right document) | {metrics['citation_accuracy']} |", f"| Mean latency | {metrics['latency_ms_mean']} ms |"]
    (args.out / "rag_report.md").write_text("\n".join(md))
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
