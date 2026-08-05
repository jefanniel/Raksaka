"""
Tests for vault.service.create_entry and vault.service.semantic_query.

These exercise the integration glue between the vault entries flow and the
Pilar 2 AI router: category-label indexing on create (including the
rollback-on-embedding-failure path, which has never been tested until now),
and the confidence-threshold-to-VaultQueryResponse mapping in semantic_query.

All Supabase client calls are mocked (MagicMock chains mimicking the
supabase-py builder pattern: .table().insert().execute(), etc). No real
network or DB calls happen here.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from src.ai_router.providers.base import EmbeddingProviderError
from src.ai_router.schemas import CandidateEntry, MatchConfidence
from src.ai_router.schemas import QueryResponse as AIQueryResponse
from src.vault.schemas import VaultEntryCreateRequest, VaultQueryRequest
from src.vault.service import create_entry, semantic_query


def make_user(user_id="00000000-0000-0000-0000-000000000001"):
    return SimpleNamespace(id=user_id)


def make_insert_result(entry_id, succeed=True):
    """Mocks client.table('vault_entries').insert(...).execute()"""
    result = MagicMock()
    result.data = [{"id": entry_id}] if succeed else []
    return result


def make_category_result(label, found=True):
    """Mocks client.table('categories').select(...).eq(...).maybe_single().execute()"""
    result = MagicMock()
    result.data = {"label": label} if found else None
    return result


def build_user_scoped_client(insert_result, category_result):
    client = MagicMock()
    client.table.return_value.insert.return_value.execute.return_value = insert_result
    client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
        category_result
    )
    return client


@pytest.mark.asyncio
class TestCreateEntry:
    async def test_success_indexes_entry_with_category_label(self, monkeypatch):
        entry_id = str(uuid4())
        user = make_user()
        payload = VaultEntryCreateRequest(
            category_id="cat-1", encrypted_payload="ciphertext-blob"
        )

        insert_result = make_insert_result(entry_id)
        category_result = make_category_result("Tier 1 Financial App")
        fake_client = build_user_scoped_client(insert_result, category_result)
        fake_service_client = MagicMock()

        monkeypatch.setattr(
            "src.vault.service.get_user_scoped_client", lambda user: fake_client
        )
        monkeypatch.setattr(
            "src.vault.service.get_service_client", lambda: fake_service_client
        )
        fake_index = AsyncMock()
        monkeypatch.setattr("src.vault.service.index_entry_category", fake_index)

        response = await create_entry(user, payload)

        assert response.id == entry_id
        fake_index.assert_awaited_once_with(entry_id, "Tier 1 Financial App", fake_service_client)

    async def test_insert_failure_raises_400_and_never_indexes(self, monkeypatch):
        user = make_user()
        payload = VaultEntryCreateRequest(category_id="bad-cat", encrypted_payload="blob")

        insert_result = make_insert_result(None, succeed=False)
        fake_client = build_user_scoped_client(insert_result, make_category_result("x"))

        monkeypatch.setattr(
            "src.vault.service.get_user_scoped_client", lambda user: fake_client
        )
        fake_index = AsyncMock()
        monkeypatch.setattr("src.vault.service.index_entry_category", fake_index)

        with pytest.raises(HTTPException) as exc_info:
            await create_entry(user, payload)

        assert exc_info.value.status_code == 400
        fake_index.assert_not_awaited()

    async def test_missing_category_label_skips_indexing(self, monkeypatch):
        entry_id = str(uuid4())
        user = make_user()
        payload = VaultEntryCreateRequest(category_id="cat-1", encrypted_payload="blob")

        insert_result = make_insert_result(entry_id)
        category_result = make_category_result(None, found=False)
        fake_client = build_user_scoped_client(insert_result, category_result)

        monkeypatch.setattr(
            "src.vault.service.get_user_scoped_client", lambda user: fake_client
        )
        fake_index = AsyncMock()
        monkeypatch.setattr("src.vault.service.index_entry_category", fake_index)

        response = await create_entry(user, payload)

        assert response.id == entry_id
        fake_index.assert_not_awaited()

    async def test_embedding_failure_rolls_back_entry_and_raises_503(self, monkeypatch):
        entry_id = str(uuid4())
        user = make_user()
        payload = VaultEntryCreateRequest(category_id="cat-1", encrypted_payload="blob")

        insert_result = make_insert_result(entry_id)
        category_result = make_category_result("Tier 1 Financial App")
        fake_client = build_user_scoped_client(insert_result, category_result)
        fake_service_client = MagicMock()

        monkeypatch.setattr(
            "src.vault.service.get_user_scoped_client", lambda user: fake_client
        )
        monkeypatch.setattr(
            "src.vault.service.get_service_client", lambda: fake_service_client
        )
        fake_index = AsyncMock(side_effect=EmbeddingProviderError("Ollama down"))
        monkeypatch.setattr("src.vault.service.index_entry_category", fake_index)

        with pytest.raises(HTTPException) as exc_info:
            await create_entry(user, payload)

        assert exc_info.value.status_code == 503
        assert "AI_UNAVAILABLE" in exc_info.value.detail

        # The rolled-back entry must be deleted via the same entry_id that
        # was inserted, so no orphaned unsearchable entry is left behind.
        fake_client.table.return_value.delete.return_value.eq.assert_called_once_with(
            "id", entry_id
        )
        fake_client.table.return_value.delete.return_value.eq.return_value.execute.assert_called_once()


@pytest.mark.asyncio
class TestSemanticQuery:
    async def test_confident_result_maps_to_single_candidate(self, monkeypatch):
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
            "src.vault.service.get_service_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert response.ai_unavailable is False
        assert len(response.candidates) == 1
        assert response.candidates[0].uuid == "e1"
        assert response.candidates[0].category_label == "Tier 1 Financial App"

    async def test_ambiguous_result_maps_to_multiple_candidates(self, monkeypatch):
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
        fake_run_search = AsyncMock(return_value=fake_ai_result)
        monkeypatch.setattr("src.vault.service.run_semantic_search", fake_run_search)
        monkeypatch.setattr(
            "src.vault.service.get_service_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert len(response.candidates) == 2

    async def test_ai_unavailable_maps_to_empty_candidates_flag_set(self, monkeypatch):
        user = make_user()
        payload = VaultQueryRequest(prompt="find my email password")

        fake_ai_result = AIQueryResponse(
            confidence=MatchConfidence.NO_MATCH,
            candidates=[],
            ai_unavailable=True,
        )
        fake_run_search = AsyncMock(return_value=fake_ai_result)
        monkeypatch.setattr("src.vault.service.run_semantic_search", fake_run_search)
        monkeypatch.setattr(
            "src.vault.service.get_service_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert response.ai_unavailable is True
        assert response.candidates == []

    async def test_no_match_without_provider_failure_also_returns_empty(self, monkeypatch):
        # NO_MATCH can happen even when the provider is healthy (score < 0.5).
        # ai_unavailable must stay False in that case, distinguishing "no
        # relevant entry" from "AI down" even though the client-facing
        # fallback behavior (manual browse) ends up the same either way.
        user = make_user()
        payload = VaultQueryRequest(prompt="something with no good match")

        fake_ai_result = AIQueryResponse(
            confidence=MatchConfidence.NO_MATCH,
            candidates=[],
            ai_unavailable=False,
        )
        fake_run_search = AsyncMock(return_value=fake_ai_result)
        monkeypatch.setattr("src.vault.service.run_semantic_search", fake_run_search)
        monkeypatch.setattr(
            "src.vault.service.get_service_client", lambda: MagicMock()
        )

        response = await semantic_query(user, payload)

        assert response.ai_unavailable is False
        assert response.candidates == []