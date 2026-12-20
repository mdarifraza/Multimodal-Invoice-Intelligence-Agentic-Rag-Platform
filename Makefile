.PHONY: install install-dev dataset lint typecheck test security run-api run-ui migrate docker-up docker-down eval eval-ablation clean
PY ?= python

install:            ## runtime deps
	$(PY) -m pip install -r backend/requirements.txt -r frontend/requirements.txt
install-dev:        ## + test/lint tooling
	$(PY) -m pip install -r backend/requirements-dev.txt -r frontend/requirements.txt
dataset:            ## regenerate the synthetic evaluation dataset
	$(PY) evaluation/make_synthetic_dataset.py
lint:
	cd backend && ruff check .
typecheck:
	cd backend && mypy app src rag --ignore-missing-imports
test:               ## unit + integration tests with coverage gate
	cd backend && pytest ../tests --cov=app --cov=src --cov=rag --cov-report=term-missing --cov-fail-under=80
security:
	bandit -r backend/app backend/src backend/rag -ll && pip-audit -r backend/requirements.txt
run-api:
	cd backend && cp -n ../.env.example .env 2>/dev/null || true && uvicorn app.main:app --reload --port 8000
run-ui:
	cd frontend && API_URL=http://localhost:8000/api/v1 streamlit run streamlit_app.py
migrate:
	cd backend && alembic upgrade head
docker-up:          ## full stack: postgres + qdrant + backend + frontend
	cp -n .env.example .env || true && docker compose up --build -d
docker-down:
	docker compose down
eval:               ## extraction + RAG evaluation -> evaluation/reports/*.md
	$(PY) evaluation/extraction_eval.py && $(PY) evaluation/rag_eval.py
eval-ablation:
	$(PY) evaluation/ablation.py
clean:
	rm -rf data .pytest_cache .mypy_cache .ruff_cache backend/.coverage
