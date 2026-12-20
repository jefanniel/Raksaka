"""
Default self-hosted embedding provider: nomic-embed-text served via Ollama.

Uses Ollama's `/api/embed` endpoint and applies nomic-embed-text's required
task prefixes (`search_document: ` when embedding category labels and
`search_query: ` when embedding user search prompts) so cosine similarity
scores remain properly calibrated.
"""

import httpx

from .base import EmbeddingProvider, EmbeddingProviderError

OLLAMA_EMBED_PATH = "/api/embed"
DEFAULT_MODEL_NAME = "nomic-embed-text"
DEFAULT_TIMEOUT_SECONDS = 10.0

DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


class NomicLocalProvider(EmbeddingProvider):
    """Calls a local Ollama instance running the nomic-embed-text model."""

    def __init__(
        self,
        base_url: str,
        model_name: str = DEFAULT_MODEL_NAME,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    async def embed(self, text: str) -> list[float]:
        url = f"{self._base_url}{OLLAMA_EMBED_PATH}"
        payload = {"model": self._model_name, "input": text}

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise EmbeddingProviderError(
                f"Ollama embedding request failed: {exc}"
            ) from exc

        embeddings = data.get("embeddings")
        if (
            isinstance(embeddings, list)
            and len(embeddings) > 0
            and isinstance(embeddings[0], list)
        ):
            return self._validate_dimension(embeddings[0])

        # Graceful fallback for older Ollama versions returning singular `embedding`.
        embedding = data.get("embedding")
        if isinstance(embedding, list):
            return self._validate_dimension(embedding)

        raise EmbeddingProviderError(
            "Ollama response missing a valid 'embeddings' field."
        )

    async def embed_document(self, text: str) -> list[float]:
        return await self.embed(f"{DOCUMENT_PREFIX}{text}")

    async def embed_query(self, text: str) -> list[float]:
        return await self.embed(f"{QUERY_PREFIX}{text}")
