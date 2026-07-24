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

    class Config:
        env_file = ".env"
        env_prefix = "RAKSAKA_"


@lru_cache
def get_settings() -> Settings:
    return Settings()
