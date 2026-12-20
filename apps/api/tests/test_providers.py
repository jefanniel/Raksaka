"""
Tests for ai_router.providers:
- NomicLocalProvider uses Ollama's /api/embed endpoint with required task prefixes
- Graceful fallback for legacy singular `embedding` response field
- EmbeddingDimensionMismatch raised loudly on wrong vector length (ADR 0006)
- Network/HTTP/malformed failures raise EmbeddingProviderError (PRD 4.2)
"""

import httpx
import pytest

from src.ai_router.providers.api_provider import APIEmbeddingProvider
from src.ai_router.providers.base import EmbeddingDimensionMismatch, EmbeddingProviderError
from src.ai_router.providers.nomic_local import NomicLocalProvider

VALID_768_VECTOR = [0.01] * 768
WRONG_DIM_VECTOR = [0.01] * 1536


@pytest.mark.asyncio
class TestNomicLocalProvider:
    async def test_embed_uses_api_embed_endpoint_and_returns_768_dims(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")
        captured = {}

        async def fake_post(self, url, json):
            captured["url"] = url
            captured["json"] = json
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embeddings": [VALID_768_VECTOR]}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        result = await provider.embed("Tier 1 Financial App")
        assert captured["url"] == "http://localhost:11434/api/embed"
        assert captured["json"] == {"model": "nomic-embed-text", "input": "Tier 1 Financial App"}
        assert result == VALID_768_VECTOR

    async def test_embed_document_adds_search_document_prefix(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")
        captured = {}

        async def fake_post(self, url, json):
            captured["input"] = json["input"]
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embeddings": [VALID_768_VECTOR]}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        await provider.embed_document("Tier 1 Financial App")
        assert captured["input"] == "search_document: Tier 1 Financial App"

    async def test_embed_query_adds_search_query_prefix(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")
        captured = {}

        async def fake_post(self, url, json):
            captured["input"] = json["input"]
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embeddings": [VALID_768_VECTOR]}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        await provider.embed_query("my bank login")
        assert captured["input"] == "search_query: my bank login"

    async def test_legacy_singular_embedding_field_still_supported(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embedding": VALID_768_VECTOR}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        result = await provider.embed("Tier 1 Financial App")
        assert len(result) == 768

    async def test_wrong_dimension_raises_dimension_mismatch(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embeddings": [WRONG_DIM_VECTOR]}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        with pytest.raises(EmbeddingDimensionMismatch):
            await provider.embed("Tier 1 Financial App")

    async def test_connection_refused_raises_provider_error_not_crash(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            raise httpx.ConnectError("connection refused", request=httpx.Request("POST", url))

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        with pytest.raises(EmbeddingProviderError):
            await provider.embed("Tier 1 Financial App")

    async def test_malformed_response_raises_provider_error(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"unexpected_field": "oops"}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        with pytest.raises(EmbeddingProviderError):
            await provider.embed("Tier 1 Financial App")

    async def test_non_2xx_status_raises_provider_error(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(500, json={"error": "model not loaded"}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        with pytest.raises(EmbeddingProviderError):
            await provider.embed("Tier 1 Financial App")


@pytest.mark.asyncio
class TestAPIEmbeddingProvider:
    async def test_requests_768_dimensions_explicitly(self, monkeypatch):
        provider = APIEmbeddingProvider(
            api_base_url="https://api.example.com/v1",
            api_key="fake-key",
            model_name="some-model",
        )
        captured_payload = {}

        async def fake_post(self, url, json, headers):
            captured_payload.update(json)
            request = httpx.Request("POST", url)
            return httpx.Response(
                200, json={"data": [{"embedding": VALID_768_VECTOR}]}, request=request
            )

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        await provider.embed("Tier 1 Financial App")
        assert captured_payload["dimensions"] == 768

    async def test_missing_data_field_raises_provider_error(self, monkeypatch):
        provider = APIEmbeddingProvider(
            api_base_url="https://api.example.com/v1",
            api_key="fake-key",
            model_name="some-model",
        )

        async def fake_post(self, url, json, headers):
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        with pytest.raises(EmbeddingProviderError):
            await provider.embed("Tier 1 Financial App")

    async def test_wrong_dimension_from_api_raises_dimension_mismatch(self, monkeypatch):
        provider = APIEmbeddingProvider(
            api_base_url="https://api.example.com/v1",
            api_key="fake-key",
            model_name="some-model-that-ignores-dimensions",
        )

        async def fake_post(self, url, json, headers):
            request = httpx.Request("POST", url)
            return httpx.Response(
                200, json={"data": [{"embedding": WRONG_DIM_VECTOR}]}, request=request
            )

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        with pytest.raises(EmbeddingDimensionMismatch):
            await provider.embed("Tier 1 Financial App")
