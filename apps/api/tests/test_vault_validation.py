from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_query_vault_requires_authorization_header():
    response = client.post("/vault/query")
    assert response.status_code == 422  # FastAPI: missing required header


def test_query_vault_rejects_malformed_authorization_header():
    response = client.post("/vault/query", headers={"Authorization": "not-bearer-format"})
    assert response.status_code == 401


def test_create_entry_requires_authorization_header():
    response = client.post(
        "/vault/entries",
        json={"category_id": "00000000-0000-0000-0000-000000000000", "encrypted_payload": "abc"},
    )
    assert response.status_code == 422


def test_retrieve_entry_requires_authorization_header():
    response = client.get("/vault/retrieve/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 422
