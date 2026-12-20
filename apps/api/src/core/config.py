"""
Application settings, loaded from environment variables.

Do not put secret values directly in this repo; this file only defines the
expected variables and safe defaults.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SALT_HMAC_SECRET = "raksaka-dev-only-salt-hmac-secret-do-not-use-in-prod"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="RAKSAKA_")

    environment: str = "development"

    # Supabase connection. Never expose the service_role key to client code.
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_anon_key: str = ""

    # Secret used to compute deterministic fake salts for unknown emails on
    # POST /auth/salt (ADR 0012). Required outside development.
    salt_hmac_secret: str = ""

    # Allowed browser origins for CORS.
    cors_origins: list[str] = ["http://localhost:3000"]

    # Embedding provider (Pillar 2 / Contextual Router). Default is
    # self-hosted nomic-embed-text via Ollama (ADR 0006).
    embedding_provider: str = "nomic-local"  # "nomic-local" or "api"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model_name: str = "nomic-embed-text"

    # Only required if embedding_provider = "api".
    embedding_api_base_url: str = ""
    embedding_api_key: str = ""
    embedding_api_model_name: str = ""

    def get_salt_hmac_secret(self) -> bytes:
        if self.salt_hmac_secret:
            return self.salt_hmac_secret.encode("utf-8")
        if self.environment.lower() == "development":
            return _DEV_SALT_HMAC_SECRET.encode("utf-8")
        raise RuntimeError(
            "RAKSAKA_SALT_HMAC_SECRET must be set outside development."
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
