from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_health_check_returns_ok_when_db_and_ai_healthy(monkeypatch):
    monkeypatch.setattr("src.main._check_database", lambda: True)
    monkeypatch.setattr("src.main._check_ai_provider", lambda: True)

    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db_ok"] is True
    assert body["ai_unavailable"] is False
    assert "environment" in body


def test_health_check_returns_degraded_when_ai_unavailable(monkeypatch):
    monkeypatch.setattr("src.main._check_database", lambda: True)
    monkeypatch.setattr("src.main._check_ai_provider", lambda: False)

    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["db_ok"] is True
    assert body["ai_unavailable"] is True


def test_health_check_returns_degraded_when_db_down(monkeypatch):
    monkeypatch.setattr("src.main._check_database", lambda: False)
    monkeypatch.setattr("src.main._check_ai_provider", lambda: True)

    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["db_ok"] is False
    assert body["ai_unavailable"] is False
