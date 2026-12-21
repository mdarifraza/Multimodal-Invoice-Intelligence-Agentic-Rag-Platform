# Ablation Study

Each row ADDS one technique to the previous row (answer accuracy per question type; retrieval on factual questions).

| Configuration | Overall | Factual | Aggregation | Multi-hop | Unanswerable (abstain) | Recall@1 | MRR | Latency (ms) |
|---|---|---|---|---|---|---|---|---|
| 1. Dense only (baseline) | 63.5% | 83.9% | 0.0% | 0.0% | 0.0% | 0.839 | 0.908 | 5.0 |
| 2. + Hybrid search (BM25 + RRF) | 75.7% | 98.9% | 0.0% | 50.0% | 0.0% | 0.989 | 0.992 | 5.6 |
| 3. + Reranking & compression | 76.5% | 100.0% | 0.0% | 50.0% | 0.0% | 1.0 | 1.0 | 6.1 |
| 4. + Self-query, rewrite, multi-query, decomposition | 76.5% | 100.0% | 0.0% | 50.0% | 0.0% | 1.0 | 1.0 | 20.8 |
| 5. + Text-to-SQL route | 91.3% | 100.0% | 100.0% | 100.0% | 0.0% | 1.0 | 1.0 | 14.7 |
| 6. + Agentic self-reflection (abstain / retry) | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 1.0 | 1.0 | 9.4 |

> Multimodal page-image retrieval (CLIP) and a cross-encoder reranker need the `ml` extra and are not part of this offline run; enable them with `RAG_MULTIMODAL=true` / `RERANKER=cross_encoder` and re-run to add rows.