from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from supabase_auth.errors import AuthApiError

from src.auth.schemas import LoginRequest, RotatePasswordRequest
from src.auth.service import get_salt_for_email, login_user, rotate_password
from src.core.rate_limit import reset_rate_limits
from src.main import app


def _resp(data):
    r = MagicMock()
    r.data = data
    return r


class TestGetSaltForEmail:
    @patch("src.auth.service.get_service_role_client")
    def test_existing_email_returns_real_salt_and_params(self, mock_service):
        client = MagicMock()
        client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {
                "kdf_salt": "a" * 32,
                "kdf_params": {
                    "algorithm": "argon2id",
                    "memory_kib": 65536,
                    "iterations": 3,
                    "parallelism": 1,
                },
            }
        )
        mock_service.return_value = client

        result = get_salt_for_email("  Alice@Example.COM ")

        assert result.kdf_salt == "a" * 32
        assert result.kdf_params.memory_kib == 65536
        client.table.return_value.select.return_value.eq.assert_called_with(
            "email", "alice@example.com"
        )

    @patch("src.auth.service.get_service_role_client")
    def test_unknown_email_returns_deterministic_hmac_salt_not_404(self, mock_service):
        client = MagicMock()
        client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            None
        )
        mock_service.return_value = client

        first = get_salt_for_email("nobody@example.com")
        second = get_salt_for_email("  NOBODY@Example.COM ")
        other = get_salt_for_email("someone-else@example.com")

        assert len(first.kdf_salt) == 32
        assert first.kdf_salt == second.kdf_salt
        assert first.kdf_salt != other.kdf_salt
        assert first.kdf_params.memory_kib == 65536


class TestLoginThrottle:
    @patch("src.auth.service.get_anon_client")
    @patch("src.auth.service.get_service_role_client")
    def test_failed_login_calls_atomic_rpc_with_normalized_email(
        self, mock_service, mock_anon
    ):
        service_client = MagicMock()
        service_client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            None
        )
        mock_service.return_value = service_client

        anon_client = MagicMock()
        anon_client.auth.sign_in_with_password.side_effect = AuthApiError(
            "Invalid login", 400, "invalid_credentials"
        )
        mock_anon.return_value = anon_client

        with pytest.raises(HTTPException) as exc:
            login_user(LoginRequest(email="  User@Example.COM ", auth_hash="x" * 64))

        assert exc.value.status_code == 401
        service_client.rpc.assert_called_once_with(
            "record_failed_login", {"p_email": "user@example.com"}
        )

    @patch("src.auth.service.get_anon_client")
    @patch("src.auth.service.get_service_role_client")
    def test_recent_repeated_failure_returns_429(self, mock_service, mock_anon):
        from datetime import datetime, timezone

        service_client = MagicMock()
        service_client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {
                "failed_count": 3,
                "last_attempt_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        mock_service.return_value = service_client

        with pytest.raises(HTTPException) as exc:
            login_user(LoginRequest(email="user@example.com", auth_hash="x" * 64))

        assert exc.value.status_code == 429
        assert "Retry-After" in exc.value.headers


class TestRotatePassword:
    def _make_user(self):
        return SimpleNamespace(id="u-1", email="alice@example.com", access_token="tok-1")

    def _make_payload(self):
        return RotatePasswordRequest(
            current_auth_hash="c" * 64,
            new_kdf_salt="s" * 32,
            new_auth_hash="n" * 64,
            new_wrapped_vault_key="new-wrapped-key",
        )

    @patch("src.auth.service.get_anon_client")
    @patch("src.auth.service.get_service_role_client")
    def test_wrong_current_password_returns_401_without_mutation(
        self, mock_service, mock_anon
    ):
        service_client = MagicMock()
        service_client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            None
        )
        mock_service.return_value = service_client

        anon_client = MagicMock()
        anon_client.auth.sign_in_with_password.side_effect = AuthApiError(
            "Invalid login", 400, "invalid_credentials"
        )
        mock_anon.return_value = anon_client

        with pytest.raises(HTTPException) as exc:
            rotate_password(self._make_user(), self._make_payload())

        assert exc.value.status_code == 401
        service_client.rpc.assert_called_once_with(
            "record_failed_login", {"p_email": "alice@example.com"}
        )
        service_client.auth.admin.update_user_by_id.assert_not_called()

    @patch("src.auth.service.get_anon_client")
    @patch("src.auth.service.get_service_role_client")
    def test_valid_rotation_uses_rpc_updates_auth_and_signs_out(
        self, mock_service, mock_anon
    ):
        service_client = MagicMock()

        def table_side_effect(name):
            tbl = MagicMock()
            if name == "login_throttle":
                tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
                    None
                )
            elif name == "profiles":
                tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
                    {"kdf_salt": "old-salt"}
                )
            elif name == "vault_keys":
                tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
                    {
                        "wrapped_vault_key": "old-wrap",
                        "key_version": 1,
                        "rotated_at": "2026-01-01T00:00:00+00:00",
                    }
                )
            return tbl

        service_client.table.side_effect = table_side_effect
        mock_service.return_value = service_client

        anon_client = MagicMock()
        anon_client.auth.sign_in_with_password.return_value = SimpleNamespace(
            session=object()
        )
        mock_anon.return_value = anon_client

        result = rotate_password(self._make_user(), self._make_payload())

        assert result.success is True
        service_client.rpc.assert_called_once_with(
            "rotate_user_envelope",
            {
                "p_user_id": "u-1",
                "p_new_kdf_salt": "s" * 32,
                "p_new_wrapped_vault_key": "new-wrapped-key",
            },
        )
        service_client.auth.admin.update_user_by_id.assert_called_once_with(
            "u-1", {"password": "n" * 64}
        )
        service_client.auth.admin.sign_out.assert_called_once_with(
            "tok-1", scope="global"
        )

    @patch("src.auth.service.get_anon_client")
    @patch("src.auth.service.get_service_role_client")
    def test_auth_update_failure_rolls_back_envelope(self, mock_service, mock_anon):
        service_client = MagicMock()
        profiles_tbl = MagicMock()
        profiles_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {"kdf_salt": "old-salt"}
        )
        vault_keys_tbl = MagicMock()
        vault_keys_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {
                "wrapped_vault_key": "old-wrap",
                "key_version": 2,
                "rotated_at": "2026-01-01T00:00:00+00:00",
            }
        )
        throttle_tbl = MagicMock()
        throttle_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            None
        )
        service_client.table.side_effect = lambda name: {
            "login_throttle": throttle_tbl,
            "profiles": profiles_tbl,
            "vault_keys": vault_keys_tbl,
        }[name]
        service_client.auth.admin.update_user_by_id.side_effect = AuthApiError(
            "boom", 500, "unexpected"
        )
        mock_service.return_value = service_client

        anon_client = MagicMock()
        anon_client.auth.sign_in_with_password.return_value = SimpleNamespace(
            session=object()
        )
        mock_anon.return_value = anon_client

        with pytest.raises(HTTPException) as exc:
            rotate_password(self._make_user(), self._make_payload())

        assert exc.value.status_code == 502
        profiles_tbl.update.assert_called_once_with({"kdf_salt": "old-salt"})
        vault_keys_tbl.update.assert_called_once_with(
            {
                "wrapped_vault_key": "old-wrap",
                "key_version": 2,
                "rotated_at": "2026-01-01T00:00:00+00:00",
            }
        )


def test_per_ip_rate_limit_blocks_salt_flood(monkeypatch):
    reset_rate_limits()
    monkeypatch.setattr(
        "src.auth.routes.get_salt_for_email",
        lambda email: {
            "kdf_salt": "a" * 32,
            "kdf_params": {
                "algorithm": "argon2id",
                "memory_kib": 65536,
                "iterations": 3,
                "parallelism": 1,
            },
        },
    )
    client = TestClient(app)

    for _ in range(30):
        resp = client.post("/auth/salt", json={"email": "user@example.com"})
        assert resp.status_code == 200

    blocked = client.post("/auth/salt", json={"email": "user@example.com"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    reset_rate_limits()
