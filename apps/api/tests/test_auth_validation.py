from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_register_rejects_invalid_email():
    response = client.post(
        "/auth/register",
        json={
            "email": "not-an-email",
            "kdf_salt": "somesalt",
            "auth_hash": "somehash",
        },
    )
    assert response.status_code == 422


def test_register_rejects_missing_auth_hash():
    response = client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "kdf_salt": "somesalt",
        },
    )
    assert response.status_code == 422


def test_salt_rejects_invalid_email():
    response = client.post("/auth/salt", json={"email": "not-an-email"})
    assert response.status_code == 422


def test_register_rejects_missing_wrapped_vault_key():
    # Per ADR 0001, an account without a wrapped Vault Key has no envelope
    # key material and cannot store any credentials, this must be required.
    response = client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "kdf_salt": "somesalt",
            "auth_hash": "somehash",
        },
    )
    assert response.status_code == 422
