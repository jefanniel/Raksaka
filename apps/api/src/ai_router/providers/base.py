"""
Abstract interface for embedding providers.

Per ADR 0006: the vector dimension is locked at 768 (matching nomic-embed-text,
the default self-hosted provider). Any provider plugged in via EMBEDDING_PROVIDER
must return exactly 768-dim vectors. Padding, truncation, or other dimension
coercion hacks are explicitly rejected (ADR 0006) because they distort cosine
similarity in ways that silently degrade the confidence thresholds in PRD 4.3.
"""

from abc import ABC, abstractmethod

EMBEDDING_DIM = 768


class EmbeddingProviderError(Exception):
    """Raised when a provider fails to produce an embedding for any reason
    (network error, model not loaded, timeout, malformed response, etc).
    Callers (the AI router service layer) catch this and translate it into
    the AI_UNAVAILABLE fail-safe response defined in PRD 4.2, never a 500."""


class EmbeddingDimensionMismatch(EmbeddingProviderError):
    """Raised when a provider returns a vector that is not exactly
    EMBEDDING_DIM long. This is treated as a hard configuration error, not
    a transient failure, since it means the provider is not actually
    compatible with the locked schema (ADR 0006)."""


class EmbeddingProvider(ABC):
    """Base interface every embedding provider must implement.

    Providers are stateless from the caller's perspective: embed() takes raw
    text and returns a vector. Any connection pooling, client reuse, or model
    loading is the provider's own internal concern.
    """

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """Return a 768-dim embedding vector for the given text.

        Raises:
            EmbeddingProviderError: on any failure to produce a vector
                (the caller should treat this as AI_UNAVAILABLE, not a 500).
            EmbeddingDimensionMismatch: if the provider's output length is
                not exactly EMBEDDING_DIM (indicates misconfiguration).
        """
        raise NotImplementedError

    def _validate_dimension(self, vector: list[float]) -> list[float]:
        """Shared helper subclasses should call before returning a vector."""
        if len(vector) != EMBEDDING_DIM:
            raise EmbeddingDimensionMismatch(
                f"{self.__class__.__name__} returned {len(vector)} dims, "
                f"expected {EMBEDDING_DIM} (ADR 0006)."
            )
        return vector