from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_query_vault_requires_authorization_header():
    response = client.post("/vault/query", json={"prompt": "bank login"})
    assert response.status_code == 401


def test_query_vault_rejects_malformed_authorization_header():
    response = client.post(
        "/vault/query",
        json={"prompt": "bank login"},
        headers={"Authorization": "not-bearer-format"},
    )
    assert response.status_code == 401


def test_create_entry_requires_authorization_header():
    response = client.post(
        "/vault/entries",
        json={
            "category_id": "00000000-0000-0000-0000-000000000000",
            "encrypted_payload": "abc",
        },
    )
    assert response.status_code == 401


def test_retrieve_entry_requires_authorization_header():
    response = client.get("/vault/retrieve/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 401


def test_retrieve_entry_rejects_invalid_uuid_path_param():
    from src.core.auth_dependency import CurrentUser, get_current_user

    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id="00000000-0000-0000-0000-000000000001",
        email="user@example.com",
        access_token="tok",
    )
    try:
        response = client.get("/vault/retrieve/not-a-valid-uuid")
        assert response.status_code == 422
    finally:
        app.dependency_overrides.clear()
