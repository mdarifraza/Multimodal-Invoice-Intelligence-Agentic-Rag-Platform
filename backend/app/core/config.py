"""Central configuration (12-factor, env driven). Every RAG technique has a feature flag so it can be ablated."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- app ---
    app_env: str = "dev"                      # dev | staging | prod
    api_keys: str = ""                        # comma separated; empty = auth disabled (dev only)
    cors_origins: str = "*"
    rate_limit_per_min: int = 120
    max_upload_mb: int = 15
    max_pages: int = 20
    data_dir: Path = Path("./data")
    database_url: str = "sqlite:///./data/app.db"

    # --- LLM / vision provider (swappable) ---
    llm_provider: str = "heuristic"           # heuristic | groq | openai | gemini
    llm_api_key: str = ""
    llm_base_url: str = ""                    # optional override of the OpenAI-compatible endpoint
    llm_text_model: str = "llama-3.3-70b-versatile"
    llm_vision_model: str = "meta-llama/llama-4-scout-17b-16e-instruct"
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2

    # --- OCR / extraction ---
    ocr_lang: str = "eng+hin"
    confidence_threshold: float = 0.85
    amount_tolerance: float = 0.02            # absolute tolerance for sum checks (currency units)
    fewshot_examples: int = 2

    # --- embeddings / vector store ---
    embedding_provider: str = "hash"          # hash (no deps) | sbert
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    vector_store: str = "memory"              # memory | qdrant
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "invoice_chunks"
    clip_model: str = "clip-ViT-B-32"

    # --- RAG technique flags (ablation friendly) ---
    rag_hybrid: bool = True
    rag_rerank: bool = True
    reranker: str = "lexical"                 # lexical | cross_encoder
    reranker_model: str = "BAAI/bge-reranker-base"
    rag_compression: bool = True
    rag_parent_child: bool = True
    rag_semantic_chunking: bool = False
    rag_self_query: bool = True
    rag_query_rewrite: bool = True
    rag_multi_query: bool = True
    rag_hyde: bool = False
    rag_stepback: bool = True
    rag_decompose: bool = True
    rag_text2sql: bool = True
    rag_multimodal: bool = False              # CLIP page-image retrieval (needs ml extra)
    rag_self_reflection: bool = True
    rag_cache: bool = True
    rag_top_k: int = 5
    rag_max_retries: int = 1

    @property
    def api_key_set(self) -> set[str]:
        return {k.strip() for k in self.api_keys.split(",") if k.strip()}

    @property
    def upload_dir(self) -> Path:
        p = self.data_dir / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
