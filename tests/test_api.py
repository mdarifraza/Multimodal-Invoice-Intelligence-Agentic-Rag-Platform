import json

import pytest
from fastapi.testclient import TestClient

from conftest import good_lines
from evaluation.make_synthetic_dataset import render_pdf

API = "/api/v1"


def upload(client, pdf, name="inv.pdf"):
    return client.post(f"{API}/documents", files={"file": (name, pdf, "application/pdf")})


def test_health_and_metrics(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"
    assert "documents_processed_total" in client.get(f"{API}/metrics").text or client.get(f"{API}/metrics").status_code == 200


def test_upload_clean_invoice_is_auto_approved_with_provenance(client, good_pdf):
    r = upload(client, good_pdf)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "auto_approved" and body["pages"] == 1
    data = body["extraction"]["data"]
    assert data["invoice_number"] == "INV-2025-0001" and data["provenance"]["total"]
    assert client.get(f"{API}/documents/{body['id']}/pages/0").headers["content-type"] == "image/png"
    assert client.get(f"{API}/documents/{body['id']}/pages/9").status_code == 404


def test_review_flow_edit_revalidate_approve(client, bad_total_pdf):
    doc = upload(client, bad_total_pdf).json()
    assert doc["status"] == "needs_review"
    queue = client.get(f"{API}/review/queue").json()
    assert len(queue) == 1 and "validation:total_mismatch" in queue[0]["reasons"]
    item = client.get(f"{API}/review/{queue[0]['id']}").json()

    # approving unchanged data is refused (422) and nothing is saved
    r = client.post(f"{API}/review/{item['id']}/approve", json={"reviewer": "bob"})
    assert r.status_code == 422
    assert any(i["code"] == "total_mismatch" for i in r.json()["detail"]["issues"])
    assert client.get(f"{API}/analytics/summary").json()["by_status"].get("approved", 0) == 0

    edited = item["extraction"]["data"]
    edited["total"] = "1534.00"
    ok = client.post(f"{API}/review/{item['id']}/approve", json={"reviewer": "bob", "data": edited})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    assert client.get(f"{API}/review/queue").json() == []
    assert client.post(f"{API}/review/{item['id']}/approve", json={"reviewer": "bob", "data": edited}).status_code == 409


def test_reject_flow(client, bad_total_pdf):
    upload(client, bad_total_pdf)
    qid = client.get(f"{API}/review/queue").json()[0]["id"]
    assert client.post(f"{API}/review/{qid}/reject", json={"reviewer": "bob", "reason": "duplicate"}).status_code == 200
    assert client.get(f"{API}/review/queue?status=rejected").json()[0]["id"] == qid
    assert client.post(f"{API}/review/9999/reject", json={}).status_code == 404


def test_upload_validation(client):
    assert client.post(f"{API}/documents", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    assert client.post(f"{API}/documents", files={"file": ("x.pdf", b"not really a pdf", "application/pdf")}).status_code == 415


def test_stateless_extract_saves_nothing(client, good_pdf):
    r = client.post(f"{API}/extract", files={"file": ("a.pdf", good_pdf, "application/pdf")})
    assert r.status_code == 200 and r.json()["decision"] == "auto_approved"
    assert client.get(f"{API}/documents").json() == []


def test_exports_and_analytics(client, good_pdf):
    upload(client, good_pdf)
    csv_text = client.get(f"{API}/export?format=csv").text
    assert "INV-2025-0001" in csv_text and "1534.00" in csv_text
    assert "Purchase" in client.get(f"{API}/export?format=tally").text
    assert client.get(f"{API}/export?format=xlsx").content[:2] == b"PK"
    assert client.get(f"{API}/export?format=nope").status_code == 400
    s = client.get(f"{API}/analytics/summary").json()
    assert s["documents"] == 1 and s["auto_approval_rate"] == 1.0


def test_chat_search_and_streaming(client, good_pdf):
    upload(client, good_pdf)
    chat = client.post(f"{API}/chat", json={"question": "What is the total of invoice INV-2025-0001?"}).json()
    assert chat["found"] and "1534.00" in chat["answer"].replace(",", "") and chat["citations"][0]["bbox"]
    assert client.post(f"{API}/chat", json={"question": "What is the total of invoice ZZZ-9999?"}).json()["found"] is False
    hits = client.post(f"{API}/search", json={"query": "INV-2025-0001", "top_k": 3}).json()
    assert hits and hits[0]["metadata"]["invoice_number"] == "INV-2025-0001"
    stream = client.post(f"{API}/chat/stream", json={"question": "What is the total of invoice INV-2025-0001?"})
    assert "event: done" in stream.text and "token" in stream.text


def test_api_key_auth(tmp_path, monkeypatch, env):
    monkeypatch.setenv("API_KEYS", "k1,k2")
    from app.core import config
    from app.main import create_app
    config.get_settings.cache_clear()
    with TestClient(create_app()) as c:
        assert c.get(f"{API}/health").status_code == 200                      # health is public
        assert c.get(f"{API}/documents").status_code == 401
        assert c.get(f"{API}/documents", headers={"x-api-key": "wrong"}).status_code == 401
        assert c.get(f"{API}/documents", headers={"x-api-key": "k2"}).status_code == 200


def test_rate_limit(monkeypatch, env):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "3")
    from app.core import config
    from app.main import create_app
    config.get_settings.cache_clear()
    with TestClient(create_app()) as c:
        codes = [c.get(f"{API}/documents").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[-1] == 429
