"""
Supabase client factory.

Two distinct clients are needed, deliberately not interchangeable:

- The service-role client bypasses RLS entirely and can perform admin auth
  operations (creating users). It must NEVER be reachable from client-side
  code and should only be used for the specific backend operations that
  genuinely require elevated privilege (registration, salt lookup).

- The anon client respects RLS and is used for operations performed on
  behalf of an authenticated end user, such as login.
"""

from functools import lru_cache

from supabase import Client, create_client

from src.core.config import get_settings


@lru_cache
def get_service_role_client() -> Client:
    settings = get_settings()
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


@lru_cache
def get_anon_client() -> Client:
    settings = get_settings()
    return create_client(settings.supabase_url, settings.supabase_anon_key)
