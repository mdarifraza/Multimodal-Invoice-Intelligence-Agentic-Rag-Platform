# Architecture Decision Records

| # | Decision | Why | Revisit when |
|---|---|---|---|
| 1 | FastAPI `BackgroundTasks` (and synchronous default) instead of Celery + Redis | One fewer moving part; a document takes ~0.5-3 s with the text layer / Tesseract. | Vision-LLM latency or volume makes requests > ~10 s, or you need retries/scheduling → add a queue. |
| 2 | One OpenAI-compatible client for Groq/OpenAI/Gemini + a deterministic `heuristic` provider | Swap vendors by env var; tests, CI and demos need no network or API key. | A provider needs a non-compatible API. |
| 3 | "No invalid record saved" enforced three times: router, `save_approved` re-validation, DB `CHECK` + ORM guard | A bug in any single layer must not be able to corrupt the books. | - |
| 4 | Agent graph written as explicit pure-Python nodes (LangGraph-shaped) | No dependency, fully testable, hard loop cap. | You need persistence/human-in-the-loop checkpoints inside the graph → move to LangGraph. |
| 5 | Hash embeddings by default, `sbert` + Qdrant for production | Zero-dependency CI; real semantic recall in prod. | Evaluate on real, messy queries; the hash embedder is only token-overlap. |
| 6 | Confidence = 0.6·LLM self-report + 0.4·grounding(on-page match × OCR conf), × 0.6 if a validation rule implicates the field | LLM self-reports are over-confident; a value that cannot be found on the page must not auto-approve. | Collect reviewer outcomes → fit isotonic/Platt calibration per field. |
| 7 | Bounding boxes stored normalized (0..1) | Independent of render DPI / preprocessing size. | - |
| 8 | `invoice_month`/`invoice_year` columns on approved_records | Dialect-independent GROUP BY for text-to-SQL (SQLite in dev, Postgres in prod). | - |
| 9 | Qdrant is derived data, rebuilt from Postgres at startup | One source of truth, simpler backups. | Index build time becomes too long → persist and snapshot Qdrant. |
