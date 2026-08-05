"""
Application settings, loaded from environment variables.

Kept deliberately thin for Phase 1. Do not put any secret values directly in
this repo, this file only defines what variables are expected, not their
values.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    environment: str = "development"

    # Supabase connection. In Phase 1 this is only used by /health and by the
    # auth module. Never put the service_role key in client-reachable code.
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_anon_key: str = ""

    # Embedding provider (Pilar 2 / Contextual Router). Default is
    # self-hosted nomic-embed-text via Ollama, per ADR 0006.
    embedding_provider: str = "nomic-local"  # "nomic-local" or "api"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model_name: str = "nomic-embed-text"

    # Only required if embedding_provider = "api". Left blank by default;
    # get_embedding_provider() raises a clear startup error if "api" is
    # selected without these set.
    embedding_api_base_url: str = ""
    embedding_api_key: str = ""
    embedding_api_model_name: str = ""

    class Config:
        env_file = ".env"
        env_prefix = "RAKSAKA_"


@lru_cache
def get_settings() -> Settings:
    return Settings()