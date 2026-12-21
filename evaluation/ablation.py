"""Ablation study: add one RAG technique at a time and measure what it buys.

Usage:
    python evaluation/ablation.py
"""

from __future__ import annotations

import json
from pathlib import Path

from common import DEFAULT_DATASET
from rag_eval import evaluate, prepare


OFF = dict(
    rag_hybrid=False,
    rag_rerank=False,
    rag_compression=False,
    rag_parent_child=False,
    rag_self_query=False,
    rag_query_rewrite=False,
    rag_multi_query=False,
    rag_decompose=False,
    rag_stepback=False,
    rag_text2sql=False,
    rag_self_reflection=False,
    rag_cache=False,
    rag_hyde=False,
    rag_multimodal=False,
)


STEPS = [
    (
        "1. Dense only (baseline)",
        {},
    ),
    (
        "2. + Hybrid search (BM25 + RRF)",
        dict(rag_hybrid=True),
    ),
    (
        "3. + Reranking & compression",
        dict(
            rag_rerank=True,
            rag_compression=True,
            rag_parent_child=True,
        ),
    ),
    (
        "4. + Self-query, rewrite, multi-query, decomposition",
        dict(
            rag_self_query=True,
            rag_query_rewrite=True,
            rag_multi_query=True,
            rag_decompose=True,
            rag_stepback=True,
        ),
    ),
    (
        "5. + Text-to-SQL route",
        dict(rag_text2sql=True),
    ),
    (
        "6. + Agentic self-reflection (abstain / retry)",
        dict(rag_self_reflection=True),
    ),
]


def main() -> None:
    # Prepare evaluation environment
    settings, factory, engine, golden, RagService, Null = prepare(
        DEFAULT_DATASET
    )

    # Start with all optional techniques disabled
    cfg = dict(OFF)

    rows = []

    # Run each ablation step
    for name, delta in STEPS:
        # Add the current technique to the previous configuration
        cfg.update(delta)

        # Create updated settings
        s = settings.model_copy(update=cfg)

        # Create RAG service
        svc = RagService(s, Null(), engine)

        # Rebuild index for this configuration
        with factory() as db:
            svc.rebuild(db)

        # Evaluate configuration
        m = evaluate(svc, golden)

        acc = m["answer_accuracy"]

        # Factual accuracy
        factual_keys = [
            k for k in acc
            if k.startswith("factual")
        ]

        factual = (
            sum(acc[k] for k in factual_keys)
            / max(len(factual_keys), 1)
        )

        # Aggregation accuracy
        aggregation_keys = [
            k for k in acc
            if k.startswith("aggregation")
        ]

        aggregation = (
            sum(acc[k] for k in aggregation_keys)
            / max(len(aggregation_keys), 1)
        )

        # Store metrics
        row = {
            "step": name,
            "overall": m["answer_accuracy_overall"],
            "factual": round(factual, 3),
            "aggregation": round(aggregation, 3),
            "multi_hop": acc.get("multi_hop", 0),
            "unanswerable": acc.get("unanswerable", 0),
            "recall@1": m["recall@1"],
            "mrr": m["mrr"],
            "latency_ms": m["latency_ms_mean"],
        }

        rows.append(row)

        # Print result
        print(row)

    # ---------------------------------------------------------
    # Save reports
    # ---------------------------------------------------------

    # Container-writable output directory
    out = Path("/tmp/evaluation-reports")

    # Create directory if it does not exist
    out.mkdir(parents=True, exist_ok=True)

    # Save JSON report
    json_path = out / "ablation.json"
    json_path.write_text(
        json.dumps(rows, indent=2),
        encoding="utf-8",
    )

    # Build Markdown report
    md = [
        "# Ablation Study\n",
        (
            "Each row ADDS one technique to the previous row "
            "(answer accuracy per question type; retrieval on factual questions).\n"
        ),
        (
            "| Configuration | Overall | Factual | Aggregation | "
            "Multi-hop | Unanswerable (abstain) | Recall@1 | MRR | Latency (ms) |"
        ),
        "|---|---|---|---|---|---|---|---|---|",
    ]

    # Add result rows
    for r in rows:
        md.append(
            f"| {r['step']} "
            f"| {r['overall']:.1%} "
            f"| {r['factual']:.1%} "
            f"| {r['aggregation']:.1%} "
            f"| {r['multi_hop']:.1%} "
            f"| {r['unanswerable']:.1%} "
            f"| {r['recall@1']} "
            f"| {r['mrr']} "
            f"| {r['latency_ms']} |"
        )

    md.extend(
        [
            "",
            (
                "> Multimodal page-image retrieval (CLIP) and a "
                "cross-encoder reranker need the `ml` extra and are "
                "not part of this offline run; enable them with "
                "`RAG_MULTIMODAL=true` / `RERANKER=cross_encoder` "
                "and re-run to add rows."
            ),
        ]
    )

    # Save Markdown report
    md_path = out / "ablation.md"
    md_path.write_text(
        "\n".join(md),
        encoding="utf-8",
    )

    # Final confirmation
    print()
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")


if __name__ == "__main__":
    main()