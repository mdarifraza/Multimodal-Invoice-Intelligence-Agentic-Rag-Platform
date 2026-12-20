from prometheus_client import Counter, Histogram

DOCS_PROCESSED = Counter("documents_processed_total", "Documents processed", ["status"])
REQUEST_LATENCY = Histogram("http_request_latency_seconds", "HTTP latency", ["method", "path"])
RAG_QUERIES = Counter("rag_queries_total", "RAG queries", ["route", "found"])
REVIEW_ACTIONS = Counter("review_actions_total", "Review actions", ["action"])
