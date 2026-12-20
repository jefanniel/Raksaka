"""
Tests for vault.service: create_entry, retrieve_entry, and semantic_query.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from src.ai_router.schemas import CandidateEntry, MatchConfidence
from src.ai_router.schemas import QueryResponse as AIQueryResponse
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryUpdateRequest,
    VaultQueryRequest,
)
from src.vault.service import (
    create_entry,
    delete_entry,
    retrieve_entry,
    semantic_query,
    update_entry,
)


def make_user(user_id="00000000-0000-0000-0000-000000000001"):
    return SimpleNamespace(id=user_id, email="user@example.com", access_token="tok")


def _resp(data):
    r = MagicMock()
    r.data = data
    return r


class TestCreateEntry:
    def test_success_with_client_uuid_does_not_call_ai_router(self, monkeypatch):
        entry_id = uuid4()
        category_id = uuid4()
        user = make_user()
        payload = VaultEntryCreateRequest(
            id=entry_id,
            category_id=category_id,
            encrypted_payload="ciphertext-blob",
        )

        categories_tbl = MagicMock()
        categories_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {"id": str(category_id)}
        )
        entries_tbl = MagicMock()
        entries_tbl.insert.return_value.execute.return_value = _resp([{"id": str(entry_id)}])

        fake_service_client = MagicMock()
        fake_service_client.table.side_effect = lambda name: {
            "categories": categories_tbl,
            "vault_entries": entries_tbl,
        }[name]

        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        response = create_entry(user, payload)

        assert response.id == str(entry_id)
        inserted_row = entries_tbl.insert.call_args[0][0]
        assert inserted_row["id"] == str(entry_id)
        assert inserted_row["user_id"] == user.id
        assert inserted_row["category_id"] == str(category_id)

    def test_invalid_category_raises_400(self, monkeypatch):
        user = make_user()
        payload = VaultEntryCreateRequest(
            category_id=uuid4(),
            encrypted_payload="ciphertext-blob",
        )
        categories_tbl = MagicMock()
        categories_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            None
        )
        fake_service_client = MagicMock()
        fake_service_client.table.return_value = categories_tbl

        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        with pytest.raises(HTTPException) as exc_info:
            create_entry(user, payload)

        assert exc_info.value.status_code == 400


class TestRetrieveEntry:
    def test_uses_atomic_audited_rpc(self, monkeypatch):
        user = make_user()
        entry_id = uuid4()
        fake_service_client = MagicMock()
        fake_service_client.rpc.return_value.execute.return_value = _resp(
            [{"id": str(entry_id), "encrypted_payload": "ct-blob"}]
        )
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        result = retrieve_entry(user, entry_id)

        assert result.uuid == str(entry_id)
        assert result.encrypted_payload == "ct-blob"
        fake_service_client.rpc.assert_called_once_with(
            "retrieve_vault_entry_audited",
            {"p_user_id": user.id, "p_entry_id": str(entry_id)},
        )

    def test_missing_entry_raises_404(self, monkeypatch):
        user = make_user()
        fake_service_client = MagicMock()
        fake_service_client.rpc.return_value.execute.return_value = _resp([])
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        with pytest.raises(HTTPException) as exc_info:
            retrieve_entry(user, uuid4())

        assert exc_info.value.status_code == 404


@pytest.mark.asyncio
class TestSemanticQuery:
    async def test_confident_result_forwards_confidence_and_single_candidate(self, monkeypatch):
        user = make_user()
        payload = VaultQueryRequest(prompt="find my BCA banking password")

        fake_ai_result = AIQueryResponse(
            confidence=MatchConfidence.CONFIDENT,
            candidates=[CandidateEntry(uuid="e1", category_label="Tier 1 Financial App")],
            ai_unavailable=False,
        )
        fake_run_search = AsyncMock(return_value=fake_ai_result)
        monkeypatch.setattr("src.vault.service.run_semantic_search", fake_run_search)
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert response.ai_unavailable is False
        assert response.confidence == MatchConfidence.CONFIDENT
        assert len(response.candidates) == 1
        assert response.candidates[0].uuid == "e1"

    async def test_ambiguous_result_forwards_confidence_and_multiple_candidates(self, monkeypatch):
        user = make_user()
        payload = VaultQueryRequest(prompt="financial app")

        fake_ai_result = AIQueryResponse(
            confidence=MatchConfidence.AMBIGUOUS,
            candidates=[
                CandidateEntry(uuid="e1", category_label="Tier 1 Financial App"),
                CandidateEntry(uuid="e2", category_label="Tier 2 Financial App"),
            ],
            ai_unavailable=False,
        )
        monkeypatch.setattr(
            "src.vault.service.run_semantic_search", AsyncMock(return_value=fake_ai_result)
        )
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert response.confidence == MatchConfidence.AMBIGUOUS
        assert len(response.candidates) == 2

    async def test_ai_unavailable_maps_to_empty_candidates_flag_set(self, monkeypatch):
        user = make_user()
        payload = VaultQueryRequest(prompt="find my email password")

        fake_ai_result = AIQueryResponse(
            confidence=MatchConfidence.NO_MATCH,
            candidates=[],
            ai_unavailable=True,
        )
        monkeypatch.setattr(
            "src.vault.service.run_semantic_search", AsyncMock(return_value=fake_ai_result)
        )
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert response.ai_unavailable is True
        assert response.confidence == MatchConfidence.NO_MATCH
        assert response.candidates == []


class TestUpdateEntry:
    def test_success_validates_category_and_calls_audited_rpc(self, monkeypatch):
        user = make_user()
        entry_id = uuid4()
        category_id = uuid4()
        payload = VaultEntryUpdateRequest(
            category_id=category_id,
            encrypted_payload="new-ciphertext-blob",
        )

        categories_tbl = MagicMock()
        categories_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {"id": str(category_id)}
        )
        fake_service_client = MagicMock()
        fake_service_client.table.return_value = categories_tbl
        fake_service_client.rpc.return_value.execute.return_value = _resp([{"id": str(entry_id)}])
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        result = update_entry(user, entry_id, payload)

        assert result.id == str(entry_id)
        fake_service_client.rpc.assert_called_once_with(
            "update_vault_entry_audited",
            {
                "p_user_id": user.id,
                "p_entry_id": str(entry_id),
                "p_category_id": str(category_id),
                "p_encrypted_payload": "new-ciphertext-blob",
            },
        )

    def test_invalid_category_raises_400_without_calling_rpc(self, monkeypatch):
        user = make_user()
        payload = VaultEntryUpdateRequest(
            category_id=uuid4(),
            encrypted_payload="new-ciphertext-blob",
        )

        categories_tbl = MagicMock()
        categories_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            None
        )
        fake_service_client = MagicMock()
        fake_service_client.table.return_value = categories_tbl
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        with pytest.raises(HTTPException) as exc_info:
            update_entry(user, uuid4(), payload)

        assert exc_info.value.status_code == 400
        fake_service_client.rpc.assert_not_called()

    def test_missing_entry_raises_404(self, monkeypatch):
        user = make_user()
        category_id = uuid4()
        payload = VaultEntryUpdateRequest(
            category_id=category_id,
            encrypted_payload="new-ciphertext-blob",
        )

        categories_tbl = MagicMock()
        categories_tbl.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = _resp(
            {"id": str(category_id)}
        )
        fake_service_client = MagicMock()
        fake_service_client.table.return_value = categories_tbl
        fake_service_client.rpc.return_value.execute.return_value = _resp([])
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        with pytest.raises(HTTPException) as exc_info:
            update_entry(user, uuid4(), payload)

        assert exc_info.value.status_code == 404


class TestDeleteEntry:
    def test_success_calls_audited_delete_rpc(self, monkeypatch):
        user = make_user()
        entry_id = uuid4()
        fake_service_client = MagicMock()
        fake_service_client.rpc.return_value.execute.return_value = _resp(True)
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        result = delete_entry(user, entry_id)

        assert result.deleted is True
        fake_service_client.rpc.assert_called_once_with(
            "delete_vault_entry_audited",
            {"p_user_id": user.id, "p_entry_id": str(entry_id)},
        )

    def test_missing_entry_raises_404(self, monkeypatch):
        user = make_user()
        fake_service_client = MagicMock()
        fake_service_client.rpc.return_value.execute.return_value = _resp(False)
        monkeypatch.setattr(
            "src.vault.service.get_service_role_client", lambda: fake_service_client
        )

        with pytest.raises(HTTPException) as exc_info:
            delete_entry(user, uuid4())

        assert exc_info.value.status_code == 404
