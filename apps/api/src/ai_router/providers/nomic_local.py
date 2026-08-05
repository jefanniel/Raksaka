"""
Default embedding provider: nomic-embed-text served locally via Ollama.

This is the default per ADR 0006 (self-hosted, keeps prompt/category text off
third-party infrastructure by default, consistent with ADR 0002's rationale).
Talks to Ollama's HTTP API (assumed running at OLLAMA_BASE_URL, default
http://localhost:11434), not an in-process model load, per my setup.
"""

import httpx

from .base import EmbeddingProvider, EmbeddingProviderError

OLLAMA_EMBED_PATH = "/api/embeddings"
DEFAULT_MODEL_NAME = "nomic-embed-text"
DEFAULT_TIMEOUT_SECONDS = 10.0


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
        payload = {"model": self._model_name, "prompt": text}

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Covers connection refused, timeout, non-2xx status, and invalid
            # JSON. All treated the same way: provider unavailable, triggers
            # the AI_UNAVAILABLE fail-safe upstream (PRD 4.2), never a 500.
            raise EmbeddingProviderError(
                f"Ollama embedding request failed: {exc}"
            ) from exc

        embedding = data.get("embedding")
        if not isinstance(embedding, list):
            raise EmbeddingProviderError(
                "Ollama response missing a valid 'embedding' field."
            )

        return self._validate_dimension(embedding)