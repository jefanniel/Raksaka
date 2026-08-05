"""
Tests for ai_router.service.query_vault and index_entry_category.

Two things are tested that matter more than usual for this module:

1. Zero prompt logging (PRD 4.5): the raw prompt string must never appear in
   any log output, under any code path, including the failure path. This is
   tested by capturing all log output at DEBUG level and asserting the
   prompt text is never present in it, for both success and provider-down
   scenarios.

2. AI_UNAVAILABLE fail-safe (PRD 4.2): a provider failure during query_vault
   must produce a normal QueryResponse with ai_unavailable=True, never an
   unhandled exception.
"""

import logging
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.ai_router.providers.base import EmbeddingProviderError
from src.ai_router.schemas import MatchConfidence
from src.ai_router.service import index_entry_category, query_vault

SECRET_PROMPT = "unlock my BCA banking password please, super secret query xyz123"


def make_fake_db(rpc_return_data):
    """Builds a MagicMock mimicking the supabase-py client chain:
    db.rpc(name, params).execute() -> object with .data"""
    fake_db = MagicMock()
    fake_execute_result = MagicMock()
    fake_execute_result.data = rpc_return_data
    fake_db.rpc.return_value.execute.return_value = fake_execute_result
    return fake_db


@pytest.mark.asyncio
class TestQueryVaultZeroPromptLogging:
    async def test_prompt_never_appears_in_logs_on_success(self, monkeypatch, caplog):
        fake_provider = AsyncMock()
        fake_provider.embed.return_value = [0.01] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )

        fake_db = make_fake_db(
            [{"entry_id": "e1", "category_label": "Tier 1 Financial App", "similarity": 0.95}]
        )

        with caplog.at_level(logging.DEBUG):
            await query_vault(SECRET_PROMPT, uuid4(), fake_db)

        assert SECRET_PROMPT not in caplog.text

    async def test_prompt_never_appears_in_logs_when_provider_fails(self, monkeypatch, caplog):
        fake_provider = AsyncMock()
        fake_provider.embed.side_effect = EmbeddingProviderError("Ollama down")
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db([])

        with caplog.at_level(logging.DEBUG):
            result = await query_vault(SECRET_PROMPT, uuid4(), fake_db)

        assert SECRET_PROMPT not in caplog.text
        assert result.ai_unavailable is True


@pytest.mark.asyncio
class TestQueryVaultFailSafe:
    async def test_provider_error_returns_ai_unavailable_not_exception(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed.side_effect = EmbeddingProviderError("connection refused")
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db([])

        # Must not raise.
        result = await query_vault("find my email password", uuid4(), fake_db)

        assert result.ai_unavailable is True
        assert result.confidence == MatchConfidence.NO_MATCH
        assert result.candidates == []

    async def test_successful_query_scopes_search_to_given_user_id(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed.return_value = [0.02] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(
            [{"entry_id": "e1", "category_label": "Tier 1 Financial App", "similarity": 0.9}]
        )
        user_id = uuid4()

        await query_vault("bank account", user_id, fake_db)

        _, call_kwargs = fake_db.rpc.call_args
        rpc_name = fake_db.rpc.call_args[0][0]
        rpc_params = fake_db.rpc.call_args[0][1]
        assert rpc_name == "match_vault_vectors"
        assert rpc_params["match_user_id"] == str(user_id)


@pytest.mark.asyncio
class TestIndexEntryCategory:
    async def test_calls_upsert_with_category_label_embedding(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed.return_value = [0.03] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(None)
        entry_id = uuid4()

        await index_entry_category(entry_id, "Tier 1 Financial App", fake_db)

        fake_provider.embed.assert_awaited_once_with("Tier 1 Financial App")
        rpc_name = fake_db.rpc.call_args[0][0]
        rpc_params = fake_db.rpc.call_args[0][1]
        assert rpc_name == "upsert_vault_vector"
        assert rpc_params["p_entry_id"] == str(entry_id)
        assert len(rpc_params["p_embedding"]) == 768

    async def test_provider_failure_propagates_for_caller_to_handle(self, monkeypatch):
        # index_entry_category deliberately does NOT catch EmbeddingProviderError
        # itself: the vault entry-creation flow (service.py's create_entry)
        # is responsible for the rollback-and-503 behavior on failure.
        fake_provider = AsyncMock()
        fake_provider.embed.side_effect = EmbeddingProviderError("Ollama down")
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(None)

        with pytest.raises(EmbeddingProviderError):
            await index_entry_category(uuid4(), "Tier 1 Financial App", fake_db)