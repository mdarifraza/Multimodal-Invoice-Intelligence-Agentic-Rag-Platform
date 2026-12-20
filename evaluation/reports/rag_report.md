# RAG evaluation

115 golden questions over 29 approved records (heuristic/extractive mode, no LLM).

| Question type | Answer accuracy |
|---|---|
| factual_total | 100.0% |
| factual_vendor | 100.0% |
| factual_date | 100.0% |
| aggregation_count | 100.0% |
| aggregation_sum | 100.0% |
| multi_hop | 100.0% |
| unanswerable | 100.0% |
| **Overall** | **100.0%** |

| Retrieval metric (factual questions) | Value |
|---|---|
| Recall@1 | 1.0 |
| Recall@5 | 1.0 |
| MRR | 1.0 |
| nDCG@5 | 1.0 |
| Citation accuracy (top citation is the right document) | 1.0 |
| Mean latency | 1.7 ms |