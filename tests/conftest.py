from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pytest

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from evaluation.make_synthetic_dataset import render_pdf  # noqa: E402
from src.validators.rules import gstin_check_char  # noqa: E402

_BODY = "27AABCS1429B1Z"
GSTIN = _BODY + gstin_check_char(_BODY)


def good_lines(number: str = "INV-2025-0001", vendor: str = "Sharma Traders Pvt Ltd", total: str = "1,534.00",
               date_str: str = "15/03/2025", gstin: str = GSTIN) -> list[str]:
    return [vendor, f"GSTIN: {gstin}", "TAX INVOICE", f"Invoice No: {number}", f"Invoice Date: {date_str}", "",
            "Description Qty Rate Amount", "Widget A 2 500.00 1,000.00", "Widget B 3 100.00 300.00", "",
            "Subtotal Rs. 1,300.00", "GST 18% Rs. 234.00", f"Total Rs. {total}"]


@pytest.fixture
def good_pdf() -> bytes:
    return render_pdf(good_lines())


@pytest.fixture
def bad_total_pdf() -> bytes:
    return render_pdf(good_lines(number="INV-2025-0002", total="1,600.00"))


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated settings, SQLite DB, upload dir and RAG singleton for every test."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("LLM_PROVIDER", "heuristic")
    monkeypatch.setenv("API_KEYS", "")
    monkeypatch.setenv("APP_ENV", "dev")
    from app.core import config, security
    from app.db import session
    from app.services import rag_service
    config.get_settings.cache_clear()
    session.configure()
    session.init_db()
    rag_service.reset_rag_service()
    security.reset_rate_limiter()
    yield config.get_settings()
    config.get_settings.cache_clear()
    rag_service.reset_rag_service()


@pytest.fixture
def db(env):
    from app.db.session import session_factory
    s = session_factory()()
    yield s
    s.close()


@pytest.fixture
def client(env):
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app()) as c:
        yield c
