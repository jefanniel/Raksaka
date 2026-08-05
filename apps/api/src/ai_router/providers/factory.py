"""
Resolves which EmbeddingProvider implementation to use, based on settings
loaded via src.core.config.get_settings() (pydantic-settings, RAKSAKA_
prefix), consistent with how Supabase connection settings are already
handled in this project. Resolved once at application startup and cached
(see get_embedding_provider's lru_cache), not re-checked per request, per
I explicit preference to avoid re-reading env vars under load.

Default: nomic-local (self-hosted, per ADR 0006).
"""

from functools import lru_cache

from src.core.config import get_settings

from .api_provider import APIEmbeddingProvider
from .base import EmbeddingProvider
from .nomic_local import NomicLocalProvider


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    """Returns a singleton EmbeddingProvider instance for the process
    lifetime. Call this once at startup (e.g. in a FastAPI dependency or
    app-state initializer), not fresh on every request."""

    settings = get_settings()
    provider_name = settings.embedding_provider

    if provider_name == "nomic-local":
        return NomicLocalProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_model_name,
        )

    if provider_name == "api":
        # Required settings for the API path. Fails fast at startup with a
        # clear error if misconfigured, rather than failing per-request.
        if not (settings.embedding_api_base_url and settings.embedding_api_key
                and settings.embedding_api_model_name):
            raise ValueError(
                "EMBEDDING_PROVIDER=api requires RAKSAKA_EMBEDDING_API_BASE_URL, "
                "RAKSAKA_EMBEDDING_API_KEY, and RAKSAKA_EMBEDDING_API_MODEL_NAME "
                "to all be set."
            )
        return APIEmbeddingProvider(
            api_base_url=settings.embedding_api_base_url,
            api_key=settings.embedding_api_key,
            model_name=settings.embedding_api_model_name,
        )

    raise ValueError(
        f"Unknown EMBEDDING_PROVIDER '{provider_name}'. "
        f"Expected 'nomic-local' or 'api'."
    )