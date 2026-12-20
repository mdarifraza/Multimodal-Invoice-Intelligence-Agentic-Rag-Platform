# Architecture

Layers: **UI (Streamlit)** → **API (FastAPI)** → **pipeline (`backend/src`)** + **RAG (`backend/rag`)** → **data (PostgreSQL, Qdrant, upload volume)**.
The UI never touches the DB or models; everything goes through the versioned REST API.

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
