# 🧾 Invoice and Receipt Intelligence Platform

![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF) ![coverage](https://img.shields.io/badge/coverage-87%25-brightgreen) ![python](https://img.shields.io/badge/python-3.11-blue) ![license](https://img.shields.io/badge/license-MIT-lightgrey)

> Reads scanned bills, invoices and receipts, extracts key fields into a strict schema, validates them with independent rules, shows **where on the page** every value came from, sends anything uncertain to a human review screen, and lets you **chat with your approved invoices** (multimodal advanced RAG). **No invalid record can be saved without review**, enforced at three layers, down to a database `CHECK` constraint.

**Live demo:** `https://<your-domain>` _(add after deploying; see [AWS deployment](#9-aws-deployment-ec2))_ · **Screenshots:** put them in `docs/screenshots/` and link them here (upload page, review screen with highlighted boxes, chat with citations, analytics).

---

## 1. Problem and audience
Small businesses and finance teams re-type invoice details by hand: slow, error-prone, and hard to audit. This system automates the boring 70% and routes the risky 30% to a person, with the evidence (page highlights, failed rules) shown next to each field.

## 2. Features
**Core (the "Done when" criteria)**
- Extract vendor, date, invoice number, line items, subtotal, tax (amount, rate, GSTIN/VAT), total, currency into a strict Pydantic v2 schema (JSON mode, repair-retry loop; `Decimal` money).
- Rule-based validation, independent of the LLM: line items sum to subtotal, subtotal + tax = total, qty × price = amount, tax rate vs amount, date parses and is not in the future, GSTIN format **and checksum**, required fields present.
- Router: auto-save only if **all validations pass AND every field confidence ≥ threshold** (default 0.85). Otherwise → review queue.
- Provenance: every value is matched back to OCR word boxes and drawn on the page.
- Field-level accuracy on 30+ documents reported by `evaluation/extraction_eval.py`; a test proves nothing invalid is saved without review.

**Multimodal advanced RAG** (each technique behind a feature flag): hybrid search (dense + BM25 + RRF), parent-child and optional semantic chunking, rich metadata + self-query filters, query rewrite / multi-query / HyDE / step-back / decomposition, reranking (lexical or cross-encoder) + contextual compression, text-to-SQL for aggregations (allow-listed, read-only), few-shot retrieval for extraction, agentic graph with self-reflection (retry, then abstain), CLIP page-image retrieval (optional), semantic cache, PII masking, prompt-injection defence, citations with document, page and bounding box.

**Platform:** FastAPI (versioned, API-key auth, rate limit, request-id JSON logs, Prometheus `/metrics`), Streamlit UI (5 pages), PostgreSQL + Alembic, Qdrant, Docker, GitHub Actions CI/CD to AWS EC2 with staging → manual approval → production and automatic rollback, CSV / Excel / Tally export.

**Stretch:** Hindi + English (Tesseract `eng+hin` in the Docker image), export to spreadsheet/accounting tool. Handwritten receipts: route through the vision LLM (`LLM_PROVIDER=groq`); not evaluated here.

## 3. Architecture

### System architecture

```mermaid
flowchart LR
  U[User] --> FE[Streamlit UI<br/>upload · review · chat · analytics]
  FE -->|REST + X-API-Key| API[FastAPI /api/v1<br/>auth · rate limit · request-id logs · /metrics]
  subgraph Pipeline[Extraction pipeline]
    ING[Ingestion<br/>PDF/image, multi-page, blank-page drop] --> PRE[Preprocess<br/>denoise + deskew scans]
    PRE --> OCR[OCR<br/>PDF text layer or Tesseract eng+hin<br/>word boxes]
    OCR --> EXT[Extractor<br/>vision LLM JSON + Pydantic repair loop<br/>heuristic fallback]
    EXT --> PROV[Provenance<br/>value → OCR boxes]
    PROV --> VAL[Validators<br/>sums · tax · dates · GSTIN checksum]
    VAL --> CONF[Confidence<br/>LLM × grounding × validation]
    CONF --> RT{Router}
  end
  API --> ING
  RT -->|all valid AND conf ≥ 0.85| AP[(approved_records<br/>CHECK validation_passed)]
  RT -->|otherwise| RQ[(review_queue)]
  RQ -->|human edits → re-validate| AP
  AP --> IDX[Indexer]
  subgraph RAG[Multimodal advanced RAG]
    IDX --> VS[(Dense store<br/>memory / Qdrant)]
    IDX --> BM[(BM25)]
    Q[Question] --> AG[Agent graph<br/>rewrite → route → retrieve → rerank → grade → generate]
    AG --> VS & BM
    AG -->|aggregation| T2S[Text-to-SQL<br/>allow-listed, read-only]
  end
  T2S --> AP
  API --> AG
  API --> DB[(PostgreSQL<br/>documents · extractions · review_queue · approved_records · audit_log)]
  API --> LLM[[Groq / OpenAI / Gemini<br/>OpenAI-compatible]]
```

### Extraction sequence

```mermaid
sequenceDiagram
  participant C as Client/UI
  participant A as FastAPI
  participant P as Pipeline
  participant D as Database
  participant R as RAG index
  C->>A: POST /documents (file)
  A->>A: validate type, size, magic bytes
  A->>P: run_pipeline(bytes)
  P->>P: ingest → preprocess → OCR → extract → provenance → validate → confidence → route
  alt auto_approved (valid AND every field ≥ threshold)
    P->>D: save_approved() re-validates, INSERT (CHECK constraint)
    D-->>R: index_record()
  else needs_review
    P->>D: INSERT review_queue (reasons)
    C->>A: POST /review/{id}/approve (edited data)
    A->>D: re-validate → 422 if still invalid, else INSERT approved_record + audit_log
    D-->>R: index_record()
  end
  A-->>C: document + extraction + validation + routing reasons
```

### RAG query flow (agentic)

```mermaid
flowchart TD
  Q[Question + history] --> RW[Rewrite to standalone]
  RW --> RO{Route}
  RO -->|aggregation: count/sum/avg/max/per vendor/month| SQL[Generate SQL → allow-list validate → read-only execute]
  SQL -->|rows| ANS1[Answer from rows]
  SQL -->|unsafe or failed| RET
  RO -->|visual question| IMG[CLIP page-image search]
  RO -->|otherwise| RET[Retrieve: self-query filters · decomposition · multi-query · HyDE<br/>dense + BM25 → RRF]
  RET --> RR[Rerank + parent expansion + compression]
  RR --> GR{Grade: identifier grounded?<br/>relevance ≥ 0.3?}
  GR -->|good| GEN[Generate with citations<br/>doc · page · bbox]
  GR -->|poor, retry left| SB[Step-back query, drop filters] --> RET
  GR -->|poor, none left| NF[Abstain: not found]
```

### Data model

```mermaid
erDiagram
  documents ||--o{ extractions : has
  extractions ||--o| review_queue : "queued as"
  extractions ||--o| approved_records : "approved as"
  documents { int id PK  string filename  string sha256  string status  int pages }
  extractions { int id PK  int document_id FK  json data  json validation  json routing_reasons  text ocr_text  string status }
  review_queue { int id PK  int extraction_id FK  string status  string reviewer  json reasons }
  approved_records { int id PK  int extraction_id FK  string vendor  string invoice_number  date invoice_date  string invoice_month  numeric total  string currency  bool validation_passed "CHECK IS TRUE" }
  audit_log { int id PK  string actor  string action  string entity  json detail }
```

### CI/CD flow

```mermaid
flowchart LR
  PR[Pull request] --> CI
  subgraph CI[CI · GitHub Actions]
    L[ruff + mypy] --> T[pytest + coverage ≥ 80%] --> E[extraction + RAG smoke eval gate]
    S[bandit + pip-audit]
    D[docker build + Trivy]
  end
  CI -->|main, success| B[Build + push images to ECR<br/>OIDC role, tags :sha and :latest]
  B --> ST[Deploy staging over SSH<br/>deploy.sh → smoke test]
  ST --> AP{Manual approval<br/>GitHub Environment}
  AP --> PR2[Deploy production<br/>deploy.sh → health check]
  PR2 -->|health fails| RB[Auto rollback to .last_good_tag]
```

### AWS deployment

```mermaid
flowchart TB
  DNS[Route 53 / DNS] --> EIP[Elastic IP]
  subgraph EC2[EC2 t3.medium · Ubuntu 22.04 · docker compose]
    NG[Nginx :80/:443<br/>TLS via Certbot] --> FE[frontend :8501]
    NG --> BE[backend :8000]
    BE --> PG[(postgres)]
    BE --> QD[(qdrant)]
    BE --> UP[(uploads volume)]
  end
  EIP --> NG
  ECR[(ECR<br/>invoice-backend · invoice-frontend)] -->|pull via instance IAM role| EC2
  GH[GitHub Actions] -->|OIDC| ECR
  GH -->|SSH deploy.sh| EC2
  EC2 -->|nightly backup.sh| S3[(S3 backups)]
  EC2 -.logs/metrics.-> CW[CloudWatch agent + alarms]
```


## 4. Tech stack and why

| Concern | Choice | Why | Alternatives considered |
|---|---|---|---|
| API | FastAPI + Pydantic v2 | Typed contracts, OpenAPI for free, async uploads | Flask (what I used before; no built-in validation), Django |
| UI | Streamlit | Fast to build review/chat screens, Python only | React (better UX, 5× the work) |
| Money | `Decimal` | Floats break `sum == total` checks | float with tolerance only |
| OCR | PDF text layer → Tesseract (eng+hin) | Text layer is exact and free; Tesseract is the offline fallback | PaddleOCR, AWS Textract (accuracy ↑, cost ↑) |
| Vision LLM | Groq Llama-4-Scout via OpenAI-compatible client | Fast, cheap, swappable | GPT-4o-mini, Gemini Flash (set `LLM_PROVIDER`) |
| DB | SQLite (dev/tests), PostgreSQL (prod) | Same SQLAlchemy code, CHECK constraint on both | MySQL |
| Migrations | Alembic | Reviewable schema history | create_all |
| Vectors | In-memory (CI) / Qdrant (prod) | Payload filtering + cosine; runs in Docker | Pinecone (managed), pgvector (fewer services) |
| Sparse | Own BM25 (identifier-aware tokenizer) | `INV-2025-0042` stays one token | rank-bm25, Elasticsearch |
| Orchestration | Pure-Python agent graph | Testable, no heavy dependency | LangGraph (same shape; swap when you need checkpoints) |
| Infra | Docker Compose on EC2, Nginx + Certbot | Simple, cheap, easy to explain | ECS/Fargate, EKS (more scalable, more moving parts) |
| CI/CD | GitHub Actions + ECR + OIDC | No long-lived AWS keys in GitHub | Jenkins, CodePipeline |

## 5. RAG techniques: what, why, where, measured impact

| Technique | Problem it solves | Code | Measured impact (synthetic ablation, see §10) |
|---|---|---|---|
| Hybrid search + RRF | Dense misses exact IDs like `INV-2025-0042`; BM25 misses paraphrases | `rag/retrievers/`, `RagService.search` | factual accuracy 83.9% → 98.9% |
| Reranking + compression + parent-child | Right doc is in the top-20 but not top-1; long pages waste context | `rag/rerank/`, `agent_graph._context` | factual 98.9% → 100%, MRR 0.99 → 1.0 |
| Self-query, rewrite, multi-query, decomposition, step-back | Constraints in the question ("from Acme above 5000 in March"), follow-ups, multi-part questions | `rag/query_transform/` | no change on this simple golden set; matters for messy real queries (see limitations) |
| Text-to-SQL (safe) | "How many / how much / which is largest" are aggregations, not retrieval | `rag/text2sql/`, `rag/guardrails/sql_safety.py` | aggregation 0% → 100%, multi-hop 50% → 100% |
| Agentic self-reflection (CRAG-style) | Retrieval always returns *something*; the model must say "not found" | `rag/agent_graph/graph.py` | abstention on unanswerable questions 0% → 100% |
| Few-shot retrieval for extraction | Vendor-specific layouts | `review_service.fewshot_examples` | LLM path only, not measured offline |
| Multimodal (CLIP page images) | Stamps, logos, handwriting, layout | `rag/indexing/images.py` | optional (`RAG_MULTIMODAL=true`), not measured here |
| Semantic cache, PII masking, injection defence | Cost/latency, privacy, untrusted document text | `rag/cache`, `rag/guardrails` | covered by tests |

## 6. Project structure
```
invoice-intelligence/
├── backend/
│   ├── app/            FastAPI: main.py, api/v1/*, core/{config,security,logging,metrics}, db/{models,session}, schemas/*, services/{pipeline,review_service,rag_service}
│   ├── src/            Pipeline stages: ingestion, preprocess, ocr, extractor (heuristic + vision LLM), provenance, confidence, validators, router, llm
│   ├── rag/            indexing, retrievers, query_transform, rerank, text2sql, agent_graph, guardrails, cache, service.py
│   ├── alembic/        migrations (0001 baseline)
│   └── pyproject.toml, requirements*.txt
├── frontend/           Streamlit app + pages/ + api_client.py + components.py (box overlay)
├── evaluation/         make_synthetic_dataset.py, extraction_eval.py, rag_eval.py, ablation.py, datasets/, reports/
├── tests/              63 tests: validators, router, ingestion, provenance/pipeline, no-invalid-saved, API, RAG
├── infra/              docker/ (Dockerfiles), nginx/, scripts/{ec2_setup,deploy,backup}.sh
├── .github/workflows/  ci.yml, cd.yml
├── docs/               architecture.md, adr/
├── docker-compose.yml  (dev)   docker-compose.prod.yml (EC2)   Makefile   .env.example
```

## 7. Setup

**One command (Docker):**
```bash
cp .env.example .env          # set LLM_PROVIDER=groq + LLM_API_KEY for the vision model (optional)
docker compose up --build
# UI  http://localhost:8501     API docs  http://localhost:8000/docs
```
**Without Docker:**
```bash
python -m venv .venv && source .venv/bin/activate
make install-dev              # needs tesseract-ocr (+ tesseract-ocr-hin) on the machine for scanned images
make run-api                  # terminal 1
make run-ui                   # terminal 2
make test                     # 63 tests, coverage gate 80%
make eval                     # evaluation/reports/*.md
```
Works fully offline with `LLM_PROVIDER=heuristic` (regex extractor + extractive answers). Add a key to use the vision LLM.

**Key environment variables** (full list with comments in `.env.example`)

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` / `LLM_API_KEY` | `heuristic` / empty | `groq`, `openai`, `gemini` |
| `CONFIDENCE_THRESHOLD` | `0.85` | below this (or any failed rule) → review |
| `API_KEYS` | empty | comma-separated; **empty disables auth (dev only)** |
| `DATABASE_URL` | SQLite | `postgresql+psycopg://…` in prod |
| `VECTOR_STORE` | `memory` | `qdrant` in prod |
| `RAG_*` | on | one flag per technique (used by the ablation) |

## 8. API (all under `/api/v1`, header `X-API-Key` when auth is on)

```bash
# upload + process (returns extraction, validation, routing reasons)
curl -F "file=@invoice.pdf" -H "X-API-Key: $KEY" http://localhost:8000/api/v1/documents
# stateless preview, nothing saved
curl -F "file=@invoice.pdf" http://localhost:8000/api/v1/extract
# review queue → item → approve with edited values (re-validated; 422 if still invalid)
curl http://localhost:8000/api/v1/review/queue
curl -X POST http://localhost:8000/api/v1/review/7/approve -H 'content-type: application/json' \
     -d '{"reviewer":"arif","data":{...edited InvoiceData...}}'
curl -X POST http://localhost:8000/api/v1/review/7/reject -H 'content-type: application/json' -d '{"reason":"duplicate"}'
# chat (citations + route + SQL + agent trace) and streaming
curl -X POST http://localhost:8000/api/v1/chat -H 'content-type: application/json' \
     -d '{"question":"How many invoices per vendor?","history":[]}'
curl -N -X POST http://localhost:8000/api/v1/chat/stream -H 'content-type: application/json' -d '{"question":"Total of invoice INV-2025-0001?"}'
# search, export, analytics, health, metrics
curl -X POST http://localhost:8000/api/v1/search -H 'content-type: application/json' -d '{"query":"INV-2025-0001","top_k":3}'
curl "http://localhost:8000/api/v1/export?format=xlsx" -o approved.xlsx      # csv | xlsx | tally
curl http://localhost:8000/api/v1/analytics/summary
curl http://localhost:8000/api/v1/health ; curl http://localhost:8000/api/v1/metrics
```
Other: `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/pages/{n}` (PNG used by the review UI). Errors: 401 bad key, 413 too large, 415 wrong type, 422 invalid/unreadable or still-invalid approval, 429 rate limit, 409 already reviewed.

## 9. CI/CD and AWS deployment (EC2)

### CI (`.github/workflows/ci.yml`) on every PR / push
ruff → mypy → pytest with **coverage ≥ 80%** → **eval gate** (`extraction_eval.py --min-accuracy 0.95`; also fails if *any* invalid record is auto-saved) → bandit + pip-audit → Docker build + Trivy (HIGH/CRITICAL).

### CD (`.github/workflows/cd.yml`) on main after CI succeeds
1. Build backend + frontend images, push to **ECR** (tags `:<git sha>` and `:latest`) using **OIDC** (no AWS keys stored in GitHub).
2. **Staging**: SSH to EC2 → `infra/scripts/deploy.sh <sha>` → `/api/v1/health` and `/_stcore/health` smoke tests.
3. **Production**: waits for manual approval (GitHub Environment *production* → Required reviewers), same deploy script.
4. `deploy.sh` pulls images, `docker compose up -d` (backend runs `alembic upgrade head` on start), polls health, records `.last_good_tag`, and **rolls back automatically** if the health check fails.

**GitHub secrets / variables to create**

| Where | Name | Value |
|---|---|---|
| repo secret | `AWS_ROLE_ARN` | IAM role trusted for GitHub OIDC with ECR push permissions |
| environment `staging` & `production` | `EC2_HOST`, `EC2_USER`, `EC2_SSH_KEY` | host/IP, `ubuntu`, private key (PEM contents) |
| environment secrets | `APP_DOMAIN` | e.g. `invoices.example.com` |

**Manual rollback:** `ssh ec2 'cd /opt/invoice-intelligence && ./infra/scripts/deploy.sh <previous-sha>'` (every merged commit has an image tagged with its sha).

### AWS setup, step by step
1. **EC2**: Ubuntu 22.04, `t3.medium` (4 GB RAM; `t3.small` works with the swap file but is tight), 30 GB gp3. Attach an **Elastic IP**.
2. **Security group**: 22 from *your IP only*; 80 and 443 from anywhere. Nothing else (Postgres/Qdrant are not published).
3. **IAM**: instance role with `AmazonEC2ContainerRegistryReadOnly` (+ S3 write to your backup bucket); the GitHub OIDC role with ECR push.
4. `bash infra/scripts/ec2_setup.sh` (installs Docker, AWS CLI, 2 GB swap, creates `/opt/invoice-intelligence`).
5. Copy `docker-compose.prod.yml`, `infra/nginx/nginx.conf`, `infra/scripts/*.sh` to `/opt/invoice-intelligence` and create `.env` there (**never commit it**): strong `POSTGRES_PASSWORD`, `API_KEYS`, `BACKEND_API_KEY` (one of the keys), `LLM_*`, `ECR_REGISTRY`, `AWS_REGION`, `DOMAIN`.
6. **Domain + TLS**: point an A record at the Elastic IP, replace `example.com` in `nginx.conf`, then `sudo certbot certonly --webroot -w /opt/invoice-intelligence/certbot-www -d your.domain` (start Nginx on port 80 first), and add a renewal cron.
7. Push to `main`. Watch Actions. Open `https://your.domain`.
8. **Ops:** `backup.sh` nightly to S3 (Postgres dump + uploads); install the CloudWatch agent for logs and alarms on CPU, disk and the `/health` check. Cost: roughly the price of one `t3.medium` + EBS + an Elastic IP + ECR storage, order of tens of USD per month (check current AWS pricing for your region). Stop the instance when you are not demoing.

## 10. Evaluation results

> ⚠️ **Read this first.** These numbers come from the **synthetic** dataset in `evaluation/datasets/synthetic/` (40 generated invoices, 6 of them rasterized JPEG scans with noise/rotation, 8 with injected defects) using the offline **heuristic** extractor. The documents share templates with the generator, so accuracy is near-perfect by construction. They prove the *pipeline, gates and metrics work*; they are **not** a claim about real-world accuracy. Re-run on SROIE / CORD / Kaggle invoices plus your own redacted bills (put them in `evaluation/datasets/real/` with a `ground_truth.json` of the same schema, run `python evaluation/extraction_eval.py --dataset evaluation/datasets/real`) and publish *those* numbers.

**Extraction (40 docs)**: `evaluation/reports/extraction_report.md`

| Metric | Result |
|---|---|
| Overall field-level accuracy | 99.7% (vendor, number, date, subtotal, tax, total, currency, line items 100%; tax ID 97.5%) |
| PDFs with text layer / scanned images (Tesseract) | 100% / 98.1% |
| Auto-approved / sent to review | 72.5% / 27.5% |
| Field accuracy among auto-approved | 100% |
| Injected defects caught by validation + routing | 8 / 8 |
| **Invalid records saved without review** | **0** |
| Confidence calibration (ECE) | 0.077 |
| Latency mean / p95 | 318.1 ms / 2.1 s (p95 = Tesseract scans) |

Three scanned invoices were *held for review even though every extracted field was correct*, because OCR word confidence on the tax ID put its score at 0.84-0.85 (threshold 0.85). That is the conservative behaviour you want from a gate, and the cost of it: extra reviewer work.

**RAG (115 golden questions over 29 approved records)**: `evaluation/reports/rag_report.md`: factual, aggregation, multi-hop and unanswerable all 100%; Recall@1 / MRR / nDCG@5 = 1.0; citation accuracy 1.0. Same synthetic caveat; the golden set is generated from the same data.

**Ablation** (each row adds one technique): `evaluation/reports/ablation.md`

| Configuration | Overall | Factual | Aggregation | Multi-hop | Unanswerable | Recall@1 |
|---|---|---|---|---|---|---|
| 1. Dense only | 63.5% | 83.9% | 0% | 0% | 0% | 0.839 |
| 2. + Hybrid (BM25 + RRF) | 75.7% | 98.9% | 0% | 50% | 0% | 0.989 |
| 3. + Rerank, compression, parent-child | 76.5% | 100% | 0% | 50% | 0% | 1.0 |
| 4. + Self-query, rewrite, multi-query, decomposition | 76.5% | 100% | 0% | 50% | 0% | 1.0 |
| 5. + Text-to-SQL | 91.3% | 100% | 100% | 100% | 0% | 1.0 |
| 6. + Agentic self-reflection | 100% | 100% | 100% | 100% | 100% | 1.0 |

Step 4 shows no gain here because the golden questions are clean; its value appears with messy, conversational real queries. I report that instead of hiding it.

**Test suite:** 63 tests, 87% line coverage (`make test`).

## 11. Design decisions and trade-offs
See `docs/adr/README.md`. Highlights: validation is independent of the LLM and enforced three times; confidence includes *grounding* (can the value be found on the page?) so hallucinated values cannot auto-approve; text-to-SQL is allow-listed and read-only; the agent abstains instead of guessing; Qdrant is derived data rebuilt from Postgres.

## 12. Limitations and future work (honest list)
- **Not yet validated on real data.** Numbers above are synthetic. Handwritten receipts and Hindi bills are supported by design (Tesseract `eng+hin`, vision LLM) but not benchmarked; only the `eng` language pack was available where this was built.
- **Local stack validation:** Docker images, docker-compose stack, backend, frontend, PostgreSQL and Qdrant have been exercised locally and the services reached healthy status. The Streamlit container health check passed, but full browser-level UI validation is not claimed here. The GitHub Actions/AWS deployment has not yet been exercised end-to-end; treat the first cloud deploy as a debugging session.
- Vision-LLM extraction, HyDE and LLM query rewriting need an API key and were not measured.
- No duplicate-invoice detection yet (add a unique `(vendor, invoice_number)` rule or fuzzy dedupe).
- Rate limiting is in-process (per worker): use Redis for multi-instance. No Celery/Redis queue, no S3 storage, no Langfuse/LangSmith tracing, no Terraform, RAGAS only stubbed behind `--ragas`. Single EC2 means a brief blip on deploy (use blue/green behind Nginx or move to ECS for zero downtime).
- Confidence weights are hand-set; calibrate per field from reviewer outcomes.
- Tax-inclusive receipts (price already includes tax) will fail `subtotal + tax = total` and go to review: safe, but extra work.

## 13. Security
API-key auth (constant-time compare), rate limit, upload type/size/magic-byte checks, non-root containers, secrets only via env (use AWS Secrets Manager in production), PII masking in logs, prompt-injection neutralisation of document text before it reaches the LLM, SQL allow-list + read-only transaction, DB-level integrity constraint, audit log of every extraction and review action, CORS configurable, TLS at Nginx, Trivy/bandit/pip-audit in CI. Uploaded invoices contain personal data: define a retention period and encrypt the EBS volume.

## 14. Interview preparation

### Pitches
**30 seconds.** "I built an invoice and receipt intelligence platform. It extracts structured data from scanned bills with a vision LLM, validates it with independent rules like totals, tax and GSTIN checksums, shows where every value came from on the page, and sends anything uncertain to a human review screen. The guarantee is that no invalid record is ever saved without review, enforced in the router, the service layer and a database CHECK constraint. On top of that there's a multimodal advanced RAG chat with hybrid search, text-to-SQL and an agent that abstains instead of hallucinating. It ships as Docker containers deployed to EC2 through GitHub Actions, with an evaluation suite and ablation study."

**2 minutes.** Problem (finance teams re-key invoices) → pipeline (ingest → OCR/text layer → vision LLM with schema + repair loop → provenance → validators → confidence → router) → the safety design (three layers, grounding-based confidence, audit log) → RAG layer (why hybrid, why text-to-SQL, why abstain) → evaluation (golden set, ablation: aggregation 0 → 100% only after adding SQL; abstention 0 → 100% only after reflection) → delivery (Docker, CI gates incl. eval gate, OIDC to ECR, staging → approval → prod, auto rollback) → honest limits (synthetic numbers; next step is SROIE/CORD and real bills).

### A. System design
**1. Walk me through the architecture.** Streamlit calls a versioned FastAPI. An upload goes through `run_pipeline`: ingest (PDF/image, blank-page drop), preprocess scans, OCR (text layer first, Tesseract fallback), extract (vision LLM JSON → Pydantic, heuristic fallback), provenance, validate, confidence, route. Auto-approved or human-approved records land in `approved_records` and are indexed into the RAG layer (dense store + BM25). Chat goes through an agent graph that routes between SQL and retrieval.
- *Why separate `src/`, `rag/`, `app/`?* Pipeline and RAG are pure libraries with no web dependency, so the evaluation scripts and tests call them directly; `app/` is only transport and persistence.
- *Where would it break first under load?* OCR/LLM latency per request and the single-process in-memory index; I'd move extraction to a queue and the index to Qdrant (already supported).

**2. Why BackgroundTasks / synchronous instead of Celery?** A document takes ~0.5 s with a text layer and ~3 s for Tesseract scans, so a queue adds operational cost without benefit at this scale. The API supports `async_mode=true` for fire-and-poll.
- *When would you add a queue?* Vision-LLM latency > ~10 s, bursts, or the need for retries/scheduling/priorities → Celery or SQS workers, idempotent tasks keyed by file sha256.
- *What do you lose with BackgroundTasks?* Tasks die with the process and have no retry; acceptable only because the upload is re-submittable.

**3. How would you scale to 1M documents?** Stateless API behind a load balancer; extraction workers off an SQS queue; S3 for files; Postgres with partitioning by month and read replicas; Qdrant cluster (sharded, payload-indexed on vendor/month/year); cache embeddings; batch the vision calls; per-tenant collections. The bottleneck is vision-LLM throughput and cost, so route text-layer PDFs around the LLM (or use the cheap model first and escalate on low confidence).
- *Cost control?* Heuristic/text-layer first, small vision model, only escalate uncertain docs, cache by sha256, few-shot to reduce retries.
- *Multi-tenancy?* `tenant_id` on every table + Qdrant payload filter + row-level security in Postgres.

**4. Why SQLite in dev and Postgres in prod?** One SQLAlchemy codebase; the CHECK constraint works on both; I added `invoice_month` columns so GROUP BY is dialect-independent. Cost: I must test on Postgres in CI (add a service container).

**5. How do you handle duplicates?** I store the sha256 but do not dedupe yet; that's a known gap. Fix: unique `(vendor, invoice_number, total)` on approved records + fuzzy match to flag near-duplicates for review.

### B. Document parsing and OCR
**6. Why use the PDF text layer before OCR?** It's exact, free and gives coordinates; OCR only for scans. This is why PDFs scored 100% and scans 98% on the synthetic set.
**7. How do you handle skewed or noisy scans?** Denoise + deskew (OpenCV minAreaRect on ink pixels, capped at ±15°) only for pages without a text layer; blank pages are dropped; unreadable files return 422.
- *Handwriting?* Tesseract is weak; route those pages to the vision LLM. Not benchmarked here.
**8. Hindi support?** Tesseract `eng+hin` in the Docker image with graceful fallback to `eng`; the extractor prompt is bilingual. Verified only the fallback path where I built it.
**9. Why normalized bounding boxes?** Independent of render DPI/preprocessing; the UI scales them to whatever image it displays.

### C. Vision LLMs and structured output
**10. How do you get reliable structured output?** JSON mode + a strict Pydantic schema with tolerant `before` validators (commas, currency symbols, day-first dates), and a repair loop that feeds the validation error back (2 retries). After that, fall back to the heuristic extractor with capped confidence so a person looks.
- *What if the model hallucinates a plausible value?* The grounding check: a value that cannot be found in the OCR words gets low confidence and goes to review. Validation rules catch arithmetic hallucinations.
- *What if it keeps returning invalid JSON?* Retries are bounded; failure degrades to heuristic + review, never to a saved record.
**11. Why a provider abstraction?** One OpenAI-compatible client covers Groq/OpenAI/Gemini; avoids lock-in and makes tests deterministic with a null provider.
**12. Prompt injection through invoice text?** Document text is treated as data in the prompt, instruction-like phrases are neutralised before generation, and, more importantly, the model has no tools or write access: the worst case is a wrong extraction, which validation/confidence/review still gates.
**13. What is few-shot retrieval for extraction?** Verified past extractions from the same vendor are retrieved and shown as examples, which helps with vendor-specific layouts. LLM path only.

### D. Validation and human-in-the-loop
**14. Which validations, and why independent of the LLM?** Line sum = subtotal, subtotal + tax = total, qty × price = amount, tax rate × base = tax, date sanity, GSTIN regex + checksum, required fields, ISO currency. An LLM cannot be the judge of its own arithmetic; rules are cheap, deterministic and explainable to a reviewer.
- *Tax-inclusive receipts?* They fail the sum rule and go to review: safe but noisy; add a per-vendor "tax-inclusive" flag.
- *Why the GSTIN checksum?* It catches OCR digit errors that a regex cannot (my injected `bad_gstin` defects).
- *What if a rule is wrong?* Rules fail *closed* (review), so a wrong rule costs reviewer time, not data quality.
**15. How is confidence computed?** `0.6 × LLM self-report + 0.4 × grounding (page match × OCR word confidence)`, multiplied by 0.6 if a validation rule implicates that field. Missing confidence is never trusted.
- *Is it calibrated?* ECE 0.077 on synthetic data. On real data I'd fit isotonic regression per field from reviewer outcomes.
- *LLM says 0.99 but is wrong?* That's why it is only 60% of the score and why validation and grounding can veto it.
**16. How do you guarantee no invalid record is saved?** Three layers: router (valid AND confident), `save_approved` re-validates (even for human edits), and the database `CHECK (validation_passed IS TRUE)` plus an ORM guard. Tests insert directly with raw SQL to prove the DB itself refuses.
- *Isn't that redundant?* Deliberately: any single-layer bug can't corrupt the books.
- *What does it NOT guarantee?* That a valid-looking record is *correct*: a consistent but wrong set of numbers can pass. Confidence/grounding and sampling audits cover that.
**17. How did you pick the 0.85 threshold?** It's a configurable default. The right method is a precision-vs-automation curve on a labeled set: choose the lowest threshold where auto-approved accuracy meets the business target.
**18. What does the reviewer flow look like?** The UI overlays boxes (green/orange/red by confidence), lists failed rules, allows edits; approve re-validates server-side (422 if still invalid), reject records a reason, every action lands in `audit_log`.

### E. RAG
**19. Why hybrid search?** Dense embeddings blur identifiers like `INV-2025-0042`; BM25 nails them but misses paraphrase. Ablation: factual accuracy 83% → 99%.
- *Why RRF instead of weighted sum?* Rank-based, needs no score normalisation across incompatible scales.
- *How do you keep identifiers whole?* The BM25 tokenizer emits both the full hyphenated token and its parts.
**20. Chunking strategy?** A record chunk and a chunk per line item (structured, metadata-rich), plus line-aware OCR child chunks under a page-level parent: retrieve small, answer with the parent. Optional semantic splitting at embedding-similarity drops.
- *When does semantic chunking pay off?* Long, unstructured multi-page documents; invoices are short, so off by default.
**21. Lexical vs cross-encoder reranker?** Lexical is free and fine for identifier-heavy queries; a cross-encoder (bge-reranker) wins on semantic queries at +100-300 ms per query. Config switch `RERANKER=cross_encoder`.
**22. Which query transformations helped?** Honestly, none on my clean golden set (row 4 of the ablation is flat). They target messy real queries: follow-ups (rewrite), compound questions (decomposition), constraints (self-query), recall (multi-query). I'd evaluate them on real user logs.
- *When use HyDE?* Short or vague queries against long documents; it costs an extra LLM call and can drift, so it's off by default.
**23. How is text-to-SQL kept safe?** Single SELECT only, no comments, keyword deny-list, table allow-list (`approved_records`), forced LIMIT, read-only transaction (`PRAGMA query_only` / `SET TRANSACTION READ ONLY`), bound parameters for user values, and a deterministic builder as fallback if the LLM output fails validation.
- *Why not let the LLM see the whole DB?* Least privilege; a prompt-injected vendor name must not reach other tables.
- *Injection via vendor names in the SQL path?* Vendor names are never interpolated, only bound parameters.
**24. What is agentic RAG here?** An explicit graph: rewrite → route (SQL / hybrid / image) → retrieve → rerank → grade → generate, with a retry using a step-back query and then abstention. `grade` checks that identifiers in the question actually appear in the retrieved context. Hard cap of 12 transitions and `rag_max_retries` prevents loops.
- *Why abstain?* Retrieval always returns something; without grading the system confidently answers about the wrong invoice. Ablation: abstention 0 → 100%.
**25. Multimodal RAG?** Optional CLIP page-image index for visual questions (stamps, logos, layout). For documents, ColPali-style late-interaction retrieval is the stronger approach; CLIP is the dependency-light option. Not benchmarked here.
**26. How do you control hallucinations?** Answer only from numbered context, cite sources, abstain via grading, extractive fallback without an LLM, structured SQL for numbers (the model never does arithmetic).
**27. Semantic cache invalidation?** Cleared whenever the index changes; TTL 15 min; only caches found answers and only when there is no chat history.
**28. How do you evaluate RAG?** A golden set across factual, aggregation, multi-hop and unanswerable questions; Recall@k, MRR, nDCG, answer accuracy per type, citation accuracy, abstention rate, plus an ablation.
- *Weakness of your golden set?* It's generated from the same synthetic data, so it's optimistic; I'd add human-written questions and RAGAS faithfulness with an LLM judge.
**29. Embeddings?** Default is a dependency-free feature-hashing embedder (CI/offline); production uses `bge-small` via sentence-transformers. I'd benchmark on real queries before claiming gains from dense retrieval.

### F. Evaluation
**30. What did the ablation teach you?** Hybrid fixes identifier retrieval; text-to-SQL is the only thing that fixes aggregation; reflection is the only thing that fixes unanswerable questions. Retrieval tricks cannot substitute for the right *route*.
**31. What is ECE?** Expected Calibration Error: the average gap between stated confidence and actual accuracy across confidence bins. Low ECE means the threshold means what it says.
**32. What are the limits of your numbers?** Synthetic templates, heuristic extractor, generated golden set: near-perfect by construction. The deliverable is the *harness and gates*; real numbers need SROIE/CORD/own bills. I state this in the README on purpose.

### G. FastAPI and code quality
**33. Auth and rate limiting?** API key header with constant-time comparison; sliding-window limiter per key/IP. It is in-process, so multi-worker/multi-instance needs Redis.
**34. Why `Decimal`?** Float sums fail equality checks (0.1 + 0.2); money must be exact with an explicit tolerance for rounding.
**35. How does streaming work?** `/chat/stream` returns Server-Sent Events: token events, then a final `done` event with citations/trace; Nginx has `proxy_buffering off` for it.
**36. How is it tested?** 63 tests: rule-by-rule validators, router boundaries, ingestion edge cases, provenance, the no-invalid-saved guarantee (including raw SQL), API flows (upload, review, auth, rate limit, exports), RAG (retrieval, SQL safety, abstention, cache, guardrails). 87% coverage, gated at 80% in CI.

### H. Docker, CI/CD, AWS
**37. Docker design?** Multi-stage (build venv, slim runtime), non-root user, HEALTHCHECK, system deps (tesseract + hin, poppler), no secrets in layers, compose with healthchecked Postgres and a Qdrant volume.
**38. Explain the CD pipeline.** CI passes on main → build images → push to ECR with the git sha → staging deploy over SSH → smoke tests → manual approval gate → production → `deploy.sh` health-checks and rolls back to `.last_good_tag` on failure.
- *Why OIDC?* No long-lived AWS keys in GitHub; the role is assumed per run.
- *How do you roll back?* Redeploy any earlier sha tag; automatic if the health check fails.
- *Zero downtime?* Not today (compose recreates containers). Options: blue/green behind Nginx, or ECS rolling deployments.
**39. Why EC2 and not ECS/Fargate/EKS?** One small service, lowest cost, easy to explain and debug. Migration path: same images → ECS service behind an ALB, RDS for Postgres, managed Qdrant or pgvector.
**40. Secrets management?** `.env` on the host with strict permissions (and never in git) is the minimum; production: AWS Secrets Manager/SSM Parameter Store injected at deploy time, instance role instead of keys.
**41. Monitoring?** JSON logs with request IDs, Prometheus `/metrics` (latency, documents by status, RAG routes, review actions), health endpoint, CloudWatch agent + alarms. Langfuse/LangSmith tracing of LLM calls is future work.

### I. Security and privacy
**42. How do you handle PII?** Masked in logs, redacted when you add real bills to eval datasets, encrypted storage, retention policy, audit log. For third-party LLMs, mask or use a provider/region that meets your compliance needs.
**43. What if someone uploads a malicious file?** Extension + size + magic-byte checks, parsing inside the container as a non-root user, page cap, and bounded processing; add antivirus scanning (ClamAV) if files are shared.

### J. Behavioural (STAR)
- **Ownership / quality bar.** *Situation:* an extractor that "worked" could still save a wrong total. *Task:* guarantee nothing invalid is saved. *Action:* independent rules, grounding-based confidence, a DB CHECK, and a test that bypasses the ORM. *Result:* 0 invalid records saved across 8 injected defects; the eval gate in CI keeps it that way.
- **Debugging.** A "valid" invoice kept failing the total check; the cause was my own regex treating `Tax ID: 32-3538365` as a negative tax amount. I found it by running the pipeline over the whole dataset and printing the OCR text of one failure, fixed the extractor, and added a test. Lesson: build the evaluation harness before tuning.
- **Honesty / trade-offs.** I reported that query transformations gave no gain on my golden set and that all numbers are synthetic, instead of presenting a perfect table as proof.

### What I would do differently
Start from real invoices (SROIE/CORD) instead of synthetic ones; calibrate confidence per field from reviewer feedback; add duplicate detection; add a queue (SQS) and S3; trace every LLM call; test on Postgres in CI; ship blue/green deploys.

### Resume bullets
- **Concise:** Built an invoice/receipt extraction platform (vision LLM, Pydantic, rule-based validation, human review) with provenance highlighting and multimodal advanced RAG; FastAPI + Streamlit + Docker, deployed to AWS EC2 via GitHub Actions CI/CD.
- **Detailed:** Designed a human-in-the-loop document pipeline that auto-approves only when independent validators (totals, tax, GSTIN checksum, dates) pass and per-field confidence ≥ 0.85, enforced by router, service re-validation and a Postgres CHECK constraint; built hybrid-search RAG with text-to-SQL and an abstaining agent graph; shipped with Docker, ECR (OIDC), staging → approval → production deploys and automatic rollback.
- **Metrics-focused** *(replace with your real-data numbers)*: Evaluation harness over 40 documents / 115 RAG questions with ablation study: hybrid search +15 pts factual accuracy, text-to-SQL took aggregation from 0% to 100%, self-reflection raised unanswerable-question abstention from 0% to 100%; 0 invalid records saved across 8 injected defects; 63 tests at 87% coverage with CI quality gates.

**LinkedIn project description:** "Invoice and Receipt Intelligence Platform: extracts structured data from scanned invoices with a vision LLM, validates it with deterministic rules, highlights where each value came from, and routes uncertain cases to a review screen so nothing invalid is saved. Includes a multimodal RAG chat (hybrid search, text-to-SQL, abstaining agent), FastAPI/Streamlit, Docker, and GitHub Actions CI/CD to AWS EC2. Python · FastAPI · Pydantic · Tesseract · Qdrant · PostgreSQL · Docker · AWS."

## 15. License and contact
MIT. Author: **Md Arif Raza**: [GitHub](https://github.com/mdarifraza) · [LinkedIn](https://linkedin.com/in/md-arif-raza-a599a2290)
