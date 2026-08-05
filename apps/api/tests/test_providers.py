"""
Tests for ai_router.providers. Focus areas:
- NomicLocalProvider correctly wraps Ollama's HTTP API
- EmbeddingDimensionMismatch raised when a provider returns the wrong
  vector length (ADR 0006's "fail loudly, don't coerce" rule)
- Any network/HTTP failure surfaces as EmbeddingProviderError, which is
  what upstream code (PRD 4.2) catches to produce AI_UNAVAILABLE, never a 500
"""

import httpx
import pytest

from src.ai_router.providers.api_provider import APIEmbeddingProvider
from src.ai_router.providers.base import EmbeddingDimensionMismatch, EmbeddingProviderError
from src.ai_router.providers.nomic_local import NomicLocalProvider

VALID_768_VECTOR = [0.01] * 768
WRONG_DIM_VECTOR = [0.01] * 1536


class MockTransport(httpx.MockTransport):
    """Thin wrapper for readability in test bodies below."""


def make_ollama_transport(response_json=None, status_code=200):
    def handler(request: httpx.Request) -> httpx.Response:
        if response_json is None:
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(status_code, json=response_json)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
class TestNomicLocalProvider:
    async def test_returns_768_dim_vector_on_success(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embedding": VALID_768_VECTOR}, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

        result = await provider.embed("Tier 1 Financial App")
        assert len(result) == 768
        assert result == VALID_768_VECTOR

    async def test_wrong_dimension_raises_dimension_mismatch(self, monkeypatch):
        provider = NomicLocalProvider(base_url="http://localhost:11434")

        async def fake_post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"embedding": WRONG_DIM_VECTOR}, request=request)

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
        # Simulates a provider/model that ignores the dimensions param,
        # e.g. does not support native truncation (ADR 0006: must fail
        # loudly, not silently coerce).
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