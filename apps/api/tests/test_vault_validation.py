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


def test_update_entry_requires_authorization_header():
    response = client.patch(
        "/vault/entries/00000000-0000-0000-0000-000000000000",
        json={
            "category_id": "00000000-0000-0000-0000-000000000000",
            "encrypted_payload": "abc",
        },
    )
    assert response.status_code == 401


def test_delete_entry_requires_authorization_header():
    response = client.delete("/vault/entries/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 401


def test_update_and_delete_reject_invalid_uuid_path_param():
    from src.core.auth_dependency import CurrentUser, get_current_user

    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id="00000000-0000-0000-0000-000000000001",
        email="user@example.com",
        access_token="tok",
    )
    try:
        patch_resp = client.patch(
            "/vault/entries/not-a-valid-uuid",
            json={
                "category_id": "00000000-0000-0000-0000-000000000000",
                "encrypted_payload": "abc",
            },
        )
        assert patch_resp.status_code == 422

        del_resp = client.delete("/vault/entries/not-a-valid-uuid")
        assert del_resp.status_code == 422
    finally:
        app.dependency_overrides.clear()
