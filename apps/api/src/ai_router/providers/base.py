"""
Abstract interface for embedding providers.

Per ADR 0006: the vector dimension is locked at 768 (matching nomic-embed-text,
the default self-hosted provider). Any provider plugged in via EMBEDDING_PROVIDER
must return exactly 768-dim vectors. Padding, truncation, or other dimension
coercion hacks are explicitly rejected (ADR 0006).
"""

from abc import ABC, abstractmethod

EMBEDDING_DIM = 768


class EmbeddingProviderError(Exception):
    """Raised when a provider fails to produce an embedding for any reason
    (network error, model not loaded, timeout, malformed response, etc).
    Callers translate this into the AI_UNAVAILABLE fail-safe response (PRD 4.2)."""


class EmbeddingDimensionMismatch(EmbeddingProviderError):
    """Raised when a provider returns a vector whose length is not EMBEDDING_DIM.
    Treated as a hard configuration error rather than a transient outage."""


class EmbeddingProvider(ABC):
    """Base interface every embedding provider must implement."""

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """Return a 768-dim embedding vector for the given text."""
        raise NotImplementedError

    async def embed_document(self, text: str) -> list[float]:
        """Embed text intended to be indexed/stored (overridden by providers
        that require task-specific prefixes, e.g. nomic-embed-text)."""
        return await self.embed(text)

    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query (overridden by providers that require
        task-specific prefixes, e.g. nomic-embed-text)."""
        return await self.embed(text)

    def _validate_dimension(self, vector: list[float]) -> list[float]:
        if len(vector) != EMBEDDING_DIM:
            raise EmbeddingDimensionMismatch(
                f"{self.__class__.__name__} returned {len(vector)} dims, "
                f"expected {EMBEDDING_DIM} (ADR 0006)."
            )
        return vector
