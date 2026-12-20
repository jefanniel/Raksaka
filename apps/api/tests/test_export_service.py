"""
Tests for src/export/service.py (Pillar 3, ADR 0008, ADR 0013).
"""

import os
import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from src.export.service import request_nonce, retrieve_batch


@dataclass
class FakeCurrentUser:
    id: str


def _mock_response(data):
    resp = MagicMock()
    resp.data = data
    return resp


class TestRequestNonce:
    @patch("src.export.service.get_service_role_client")
    def test_success_returns_nonce_and_expiry(self, mock_get_service_client):
        user = FakeCurrentUser(id=str(uuid.uuid4()))
        entry_ids = [uuid.uuid4(), uuid.uuid4()]

        service_client = MagicMock()
        service_client.table.return_value.select.return_value.in_.return_value.eq.return_value.execute.return_value = _mock_response(
            [{"id": str(e)} for e in entry_ids]
        )
        service_client.table.return_value.insert.return_value.execute.return_value = (
            _mock_response(None)
        )
        mock_get_service_client.return_value = service_client

        before = datetime.now(timezone.utc)
        result = request_nonce(user, entry_ids)
        after = datetime.now(timezone.utc)

        assert isinstance(result.nonce, str) and len(result.nonce) > 20
        assert (
            before + timedelta(seconds=115)
            <= result.expires_at
            <= after + timedelta(seconds=125)
        )
        service_client.table.return_value.select.return_value.in_.return_value.eq.assert_called_once_with(
            "user_id", user.id
        )
        service_client.table.assert_any_call("export_nonces")

    @patch("src.export.service.get_service_role_client")
    def test_rejects_when_entry_not_owned(self, mock_get_service_client):
        user = FakeCurrentUser(id=str(uuid.uuid4()))
        entry_ids = [uuid.uuid4(), uuid.uuid4()]

        service_client = MagicMock()
        service_client.table.return_value.select.return_value.in_.return_value.eq.return_value.execute.return_value = _mock_response(
            [{"id": str(entry_ids[0])}]
        )
        mock_get_service_client.return_value = service_client

        with pytest.raises(HTTPException) as exc_info:
            request_nonce(user, entry_ids)

        assert exc_info.value.status_code == 404
        service_client.table.return_value.insert.assert_not_called()


class TestRetrieveBatch:
    @patch("src.export.service.get_service_role_client")
    def test_success_returns_entries_and_writes_uppercase_audit_rows(
        self, mock_get_service_client
    ):
        user = FakeCurrentUser(id=str(uuid.uuid4()))
        entry_ids = [str(uuid.uuid4()), str(uuid.uuid4())]

        service_client = MagicMock()
        service_client.rpc.return_value.execute.return_value = _mock_response(entry_ids)
        service_client.table.return_value.select.return_value.in_.return_value.eq.return_value.execute.return_value = _mock_response(
            [{"id": eid, "encrypted_payload": f"ct-{eid}"} for eid in entry_ids]
        )
        service_client.table.return_value.insert.return_value.execute.return_value = (
            _mock_response(None)
        )
        mock_get_service_client.return_value = service_client

        result = retrieve_batch(user, "some-nonce")

        assert len(result.entries) == 2
        assert {e.entry_id for e in result.entries} == {uuid.UUID(i) for i in entry_ids}
        service_client.rpc.assert_called_once_with(
            "claim_export_nonce", {"p_nonce": "some-nonce", "p_user_id": user.id}
        )
        audit_rows = service_client.table.return_value.insert.call_args[0][0]
        assert len(audit_rows) == 2
        assert all(row["export_nonce"] == "some-nonce" for row in audit_rows)
        assert all(row["action"] == "EXPORT" for row in audit_rows)

    @patch("src.export.service.get_service_role_client")
    def test_invalid_or_expired_or_used_nonce_raises_410(self, mock_get_service_client):
        service_client = MagicMock()
        service_client.rpc.return_value.execute.return_value = _mock_response(None)
        mock_get_service_client.return_value = service_client

        with pytest.raises(HTTPException) as exc_info:
            retrieve_batch(FakeCurrentUser(id=str(uuid.uuid4())), "bad-nonce")

        assert exc_info.value.status_code == 410
        service_client.table.assert_not_called()

    @patch("src.export.service.get_service_role_client")
    def test_partial_entry_missing_fails_whole_batch_zero_audit_rows(
        self, mock_get_service_client
    ):
        user = FakeCurrentUser(id=str(uuid.uuid4()))
        claimed_ids = [str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())]

        service_client = MagicMock()
        service_client.rpc.return_value.execute.return_value = _mock_response(claimed_ids)
        service_client.table.return_value.select.return_value.in_.return_value.eq.return_value.execute.return_value = _mock_response(
            [
                {"id": claimed_ids[0], "encrypted_payload": "ct-0"},
                {"id": claimed_ids[1], "encrypted_payload": "ct-1"},
            ]
        )
        mock_get_service_client.return_value = service_client

        with pytest.raises(HTTPException) as exc_info:
            retrieve_batch(user, "some-nonce")

        assert exc_info.value.status_code == 409
        service_client.table.return_value.insert.assert_not_called()


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("EXPORT_TEST_SUPABASE_URL")
    or not os.environ.get("EXPORT_TEST_SUPABASE_SERVICE_KEY"),
    reason="Requires a real test database; set EXPORT_TEST_SUPABASE_URL and "
    "EXPORT_TEST_SUPABASE_SERVICE_KEY to run this test.",
)
class TestConcurrentClaimIntegration:
    def test_concurrent_claim_only_one_succeeds(self):
        from supabase import create_client

        client = create_client(
            os.environ["EXPORT_TEST_SUPABASE_URL"],
            os.environ["EXPORT_TEST_SUPABASE_SERVICE_KEY"],
        )

        test_email = f"export-race-test-{uuid.uuid4()}@raksaka.invalid"
        created_user = client.auth.admin.create_user(
            {
                "email": test_email,
                "password": secrets.token_urlsafe(32),
                "email_confirm": True,
            }
        )
        test_user_id = created_user.user.id

        nonce = f"test-nonce-{uuid.uuid4()}"
        entry_ids = [str(uuid.uuid4()), str(uuid.uuid4())]

        client.table("export_nonces").insert(
            {
                "nonce": nonce,
                "user_id": test_user_id,
                "entry_ids": entry_ids,
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
                "used": False,
            }
        ).execute()

        try:
            def claim():
                return (
                    client.rpc(
                        "claim_export_nonce",
                        {"p_nonce": nonce, "p_user_id": test_user_id},
                    )
                    .execute()
                    .data
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: claim(), range(2)))

            successes = [r for r in results if r]
            failures = [r for r in results if not r]

            assert len(successes) == 1
            assert len(failures) == 1
        finally:
            client.table("export_nonces").delete().eq("nonce", nonce).execute()
            client.auth.admin.delete_user(test_user_id)
