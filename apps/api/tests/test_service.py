"""
Tests for ai_router.service.query_vault and ensure_category_embeddings (ADR 0014).
"""

import logging
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.ai_router.providers.base import EmbeddingDimensionMismatch, EmbeddingProviderError
from src.ai_router.schemas import MatchConfidence
from src.ai_router.service import ensure_category_embeddings, query_vault

SECRET_PROMPT = "unlock my BCA banking password please, super secret query xyz123"


def make_fake_db(
    unembedded_categories=None,
    category_matches=None,
    user_entries=None,
):
    fake_db = MagicMock()

    categories_tbl = MagicMock()
    categories_res = MagicMock()
    categories_res.data = unembedded_categories or []
    categories_tbl.select.return_value.is_.return_value.execute.return_value = categories_res

    entries_tbl = MagicMock()
    entries_res = MagicMock()
    entries_res.data = user_entries or []
    entries_tbl.select.return_value.eq.return_value.in_.return_value.execute.return_value = (
        entries_res
    )

    fake_db.table.side_effect = lambda name: {
        "categories": categories_tbl,
        "vault_entries": entries_tbl,
    }[name]

    rpc_res = MagicMock()
    rpc_res.data = category_matches or []
    fake_db.rpc.return_value.execute.return_value = rpc_res
    return fake_db


@pytest.mark.asyncio
class TestQueryVaultZeroPromptLogging:
    async def test_prompt_never_appears_in_logs_on_success(self, monkeypatch, caplog):
        fake_provider = AsyncMock()
        fake_provider.embed_query.return_value = [0.01] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(
            category_matches=[
                {"category_id": "c1", "category_label": "Tier 1 Financial App", "similarity": 0.95}
            ],
            user_entries=[
                {"id": "e1", "category_id": "c1", "categories": {"label": "Tier 1 Financial App"}}
            ],
        )

        with caplog.at_level(logging.DEBUG):
            result = await query_vault(SECRET_PROMPT, uuid4(), fake_db)

        assert SECRET_PROMPT not in caplog.text
        assert result.confidence == MatchConfidence.CONFIDENT
        assert len(result.candidates) == 1

    async def test_prompt_never_appears_in_logs_when_provider_fails(self, monkeypatch, caplog):
        fake_provider = AsyncMock()
        fake_provider.embed_query.side_effect = EmbeddingProviderError("Ollama down")
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db()

        with caplog.at_level(logging.DEBUG):
            result = await query_vault(SECRET_PROMPT, uuid4(), fake_db)

        assert SECRET_PROMPT not in caplog.text
        assert result.ai_unavailable is True


@pytest.mark.asyncio
class TestQueryVaultCategorySemantics:
    async def test_provider_error_returns_ai_unavailable_not_exception(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed_query.side_effect = EmbeddingProviderError("connection refused")
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db()

        result = await query_vault("find my email password", uuid4(), fake_db)

        assert result.ai_unavailable is True
        assert result.confidence == MatchConfidence.NO_MATCH
        assert result.candidates == []

    async def test_dimension_mismatch_fails_loudly_not_ai_unavailable(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed_query.side_effect = EmbeddingDimensionMismatch("wrong dim")
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db()

        with pytest.raises(EmbeddingDimensionMismatch):
            await query_vault("find my email password", uuid4(), fake_db)

    async def test_scopes_search_to_given_user_id_via_match_user_categories(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed_query.return_value = [0.02] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(
            category_matches=[
                {"category_id": "c1", "category_label": "Tier 1 Financial App", "similarity": 0.9}
            ],
            user_entries=[
                {"id": "e1", "category_id": "c1", "categories": {"label": "Tier 1 Financial App"}}
            ],
        )
        user_id = uuid4()

        await query_vault("bank account", user_id, fake_db)

        rpc_name, rpc_params = fake_db.rpc.call_args[0]
        assert rpc_name == "match_user_categories"
        assert rpc_params["match_user_id"] == str(user_id)

    async def test_multiple_entries_in_confident_category_downgrade_to_ambiguous(
        self, monkeypatch
    ):
        fake_provider = AsyncMock()
        fake_provider.embed_query.return_value = [0.02] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(
            category_matches=[
                {"category_id": "c1", "category_label": "Tier 1 Financial App", "similarity": 0.95}
            ],
            user_entries=[
                {"id": "e1", "category_id": "c1", "categories": {"label": "Tier 1 Financial App"}},
                {"id": "e2", "category_id": "c1", "categories": {"label": "Tier 1 Financial App"}},
            ],
        )

        result = await query_vault("bank login", uuid4(), fake_db)

        assert result.confidence == MatchConfidence.AMBIGUOUS
        assert len(result.candidates) == 2


@pytest.mark.asyncio
class TestEnsureCategoryEmbeddings:
    async def test_embeds_and_upserts_only_missing_categories(self, monkeypatch):
        fake_provider = AsyncMock()
        fake_provider.embed_document.return_value = [0.03] * 768
        monkeypatch.setattr(
            "src.ai_router.service.get_embedding_provider", lambda: fake_provider
        )
        fake_db = make_fake_db(
            unembedded_categories=[{"id": "c1", "label": "Tier 1 Financial App"}]
        )

        await ensure_category_embeddings(fake_db)

        fake_provider.embed_document.assert_awaited_once_with("Tier 1 Financial App")
        rpc_name, rpc_params = fake_db.rpc.call_args[0]
        assert rpc_name == "upsert_category_embedding"
        assert rpc_params["p_category_id"] == "c1"
        assert len(rpc_params["p_embedding"]) == 768
