"""
Resolves which EmbeddingProvider implementation to use from application settings
(loaded via pydantic-settings with the RAKSAKA_ prefix). Cached as a process-wide
singleton so settings are not re-evaluated on every request.

Default: nomic-local (self-hosted, ADR 0006).
"""

from functools import lru_cache

from src.core.config import get_settings

from .api_provider import APIEmbeddingProvider
from .base import EmbeddingProvider
from .nomic_local import NomicLocalProvider


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    provider_name = settings.embedding_provider

    if provider_name == "nomic-local":
        return NomicLocalProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_model_name,
        )

    if provider_name == "api":
        if not (
            settings.embedding_api_base_url
            and settings.embedding_api_key
            and settings.embedding_api_model_name
        ):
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
        "Expected 'nomic-local' or 'api'."
    )
