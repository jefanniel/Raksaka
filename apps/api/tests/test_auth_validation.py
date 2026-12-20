from fastapi.testclient import TestClient

from src.core.rate_limit import reset_rate_limits
from src.main import app

client = TestClient(app)


def setup_function():
    reset_rate_limits()


def test_register_rejects_invalid_email():
    response = client.post(
        "/auth/register",
        json={
            "email": "not-an-email",
            "kdf_salt": "a" * 32,
            "auth_hash": "b" * 64,
            "wrapped_vault_key": "wrapped",
        },
    )
    assert response.status_code == 422


def test_register_rejects_missing_auth_hash():
    response = client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "kdf_salt": "a" * 32,
            "wrapped_vault_key": "wrapped",
        },
    )
    assert response.status_code == 422


def test_register_rejects_missing_wrapped_vault_key():
    response = client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "kdf_salt": "a" * 32,
            "auth_hash": "b" * 64,
        },
    )
    assert response.status_code == 422


def test_register_rejects_short_salt():
    response = client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "kdf_salt": "short",
            "auth_hash": "b" * 64,
            "wrapped_vault_key": "wrapped",
        },
    )
    assert response.status_code == 422


def test_register_rejects_downgraded_kdf_params():
    response = client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "kdf_salt": "a" * 32,
            "auth_hash": "b" * 64,
            "wrapped_vault_key": "wrapped",
            "kdf_params": {
                "algorithm": "argon2id",
                "memory_kib": 8,
                "iterations": 1,
                "parallelism": 1,
            },
        },
    )
    assert response.status_code == 422


def test_salt_rejects_invalid_email():
    response = client.post("/auth/salt", json={"email": "not-an-email"})
    assert response.status_code == 422


def test_email_is_normalized_on_schemas():
    from src.auth.schemas import LoginRequest, SaltRequest

    assert SaltRequest(email="  User@Example.COM ").email == "user@example.com"
    assert (
        LoginRequest(email="  User@Example.COM ", auth_hash="h" * 64).email
        == "user@example.com"
    )


def test_rotate_password_requires_current_auth_hash():
    from pydantic import ValidationError
    from src.auth.schemas import RotatePasswordRequest

    with __import__("pytest").raises(ValidationError):
        RotatePasswordRequest(
            new_kdf_salt="a" * 32,
            new_auth_hash="b" * 64,
            new_wrapped_vault_key="wrapped",
        )
