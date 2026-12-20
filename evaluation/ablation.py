"""Ablation study: add one RAG technique at a time and measure what it buys.
Usage: python evaluation/ablation.py"""
from __future__ import annotations

import json
from pathlib import Path

from common import DEFAULT_DATASET
from rag_eval import evaluate, prepare

OFF = dict(rag_hybrid=False, rag_rerank=False, rag_compression=False, rag_parent_child=False, rag_self_query=False,
           rag_query_rewrite=False, rag_multi_query=False, rag_decompose=False, rag_stepback=False, rag_text2sql=False,
           rag_self_reflection=False, rag_cache=False, rag_hyde=False, rag_multimodal=False)
STEPS = [
    ("1. Dense only (baseline)", {}),
    ("2. + Hybrid search (BM25 + RRF)", dict(rag_hybrid=True)),
    ("3. + Reranking & compression", dict(rag_rerank=True, rag_compression=True, rag_parent_child=True)),
    ("4. + Self-query, rewrite, multi-query, decomposition", dict(rag_self_query=True, rag_query_rewrite=True, rag_multi_query=True, rag_decompose=True, rag_stepback=True)),
    ("5. + Text-to-SQL route", dict(rag_text2sql=True)),
    ("6. + Agentic self-reflection (abstain / retry)", dict(rag_self_reflection=True)),
]


def main() -> None:
    settings, factory, engine, golden, RagService, Null = prepare(DEFAULT_DATASET)
    cfg = dict(OFF)
    rows = []
    for name, delta in STEPS:
        cfg.update(delta)
        s = settings.model_copy(update=cfg)
        svc = RagService(s, Null(), engine)
        with factory() as db:
            svc.rebuild(db)
        m = evaluate(svc, golden)
        acc = m["answer_accuracy"]
        factual = sum(acc[k] for k in acc if k.startswith("factual")) / max(sum(1 for k in acc if k.startswith("factual")), 1)
        agg = sum(acc[k] for k in acc if k.startswith("aggregation")) / max(sum(1 for k in acc if k.startswith("aggregation")), 1)
        rows.append({"step": name, "overall": m["answer_accuracy_overall"], "factual": round(factual, 3), "aggregation": round(agg, 3),
                     "multi_hop": acc.get("multi_hop", 0), "unanswerable": acc.get("unanswerable", 0), "recall@1": m["recall@1"],
                     "mrr": m["mrr"], "latency_ms": m["latency_ms_mean"]})
        print(rows[-1])
    out = Path(__file__).parent / "reports"
    (out / "ablation.json").write_text(json.dumps(rows, indent=2))
    md = ["# Ablation study\n", "Each row ADDS one technique to the previous row (answer accuracy per question type; retrieval on factual questions).\n",
          "| Configuration | Overall | Factual | Aggregation | Multi-hop | Unanswerable (abstain) | Recall@1 | MRR | Latency (ms) |", "|---|---|---|---|---|---|---|---|---|",
          *[f"| {r['step']} | {r['overall']:.1%} | {r['factual']:.1%} | {r['aggregation']:.1%} | {r['multi_hop']:.1%} | {r['unanswerable']:.1%} | {r['recall@1']} | {r['mrr']} | {r['latency_ms']} |" for r in rows],
          "\n> Multimodal page-image retrieval (CLIP) and a cross-encoder reranker need the `ml` extra and are not part of this offline run; "
          "enable them with `RAG_MULTIMODAL=true` / `RERANKER=cross_encoder` and re-run to add rows."]
    (out / "ablation.md").write_text("\n".join(md))


if __name__ == "__main__":
    main()
