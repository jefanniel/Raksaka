"""
Optional API-based embedding provider.

Not active by default (nomic-embed-text/local is the default per ADR 0006).
Enabled only when EMBEDDING_PROVIDER=api is set. Per ADR 0006, any API
provider plugged in here MUST natively output 768-dim vectors (e.g. via a
provider's own 'dimensions' parameter that truncates at the model's training
level). This module intentionally does NOT implement any padding/truncation
fallback: if the configured provider/model cannot honestly produce 768 dims,
this should fail loudly at startup rather than silently degrade similarity
search quality (ADR 0006 explicitly rejects that trade-off).

This is a template/stub. Fill in the actual HTTP call for whichever API
provider is chosen; the shape below assumes an OpenAI-compatible embeddings
endpoint that accepts a 'dimensions' parameter.
"""

import httpx

from .base import EmbeddingProvider, EmbeddingProviderError

DEFAULT_TIMEOUT_SECONDS = 10.0
REQUIRED_DIMENSIONS = 768


class APIEmbeddingProvider(EmbeddingProvider):
    """Generic API-based provider. Requires a provider/model combination that
    natively supports 768-dim output; does not coerce dimensions itself."""

    def __init__(
        self,
        api_base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._api_base_url = api_base_url.rstrip("/")
        self._api_key = api_key
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    async def embed(self, text: str) -> list[float]:
        url = f"{self._api_base_url}/embeddings"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload = {
            "model": self._model_name,
            "input": text,
            # Ask the provider to natively truncate to 768 dims, if it
            # supports this parameter. If the chosen model/provider does not
            # support it, this provider is not compatible per ADR 0006 and
            # should not be configured.
            "dimensions": REQUIRED_DIMENSIONS,
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise EmbeddingProviderError(
                f"API embedding request failed: {exc}"
            ) from exc

        try:
            embedding = data["data"][0]["embedding"]
        except (KeyError, IndexError, TypeError) as exc:
            raise EmbeddingProviderError(
                "API response missing expected embedding structure."
            ) from exc

        return self._validate_dimension(embedding)