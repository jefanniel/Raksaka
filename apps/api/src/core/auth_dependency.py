"""
Auth dependency for RLS-scoped requests.

/vault/* endpoints must never use the service-role client for reads/writes
performed on behalf of a specific user, that would bypass RLS entirely.
Instead we verify the caller's access token and hand back a Supabase client
authenticated as that user, so auth.uid() in RLS policies resolves correctly.
"""

from dataclasses import dataclass

from fastapi import Header, HTTPException, status
from supabase import Client, create_client
from supabase_auth.errors import AuthApiError

from src.core.config import get_settings


@dataclass
class CurrentUser:
    id: str
    email: str | None
    access_token: str


def get_current_user(authorization: str = Header(...)) -> CurrentUser:
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header.",
        )
    token = authorization.removeprefix("Bearer ").strip()

    settings = get_settings()
    # A short-lived, unauthenticated client purely to validate the token.
    verifier = create_client(settings.supabase_url, settings.supabase_anon_key)
    try:
        user_response = verifier.auth.get_user(token)
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        ) from exc

    if user_response is None or user_response.user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        )

    return CurrentUser(
        id=user_response.user.id,
        email=user_response.user.email,
        access_token=token,
    )


def get_user_scoped_client(user: CurrentUser) -> Client:
    """
    Returns a fresh Supabase client (never cached/shared across requests)
    authenticated as the given user via their access token. All table
    queries made through this client are subject to RLS as that user,
    exactly as if the request came directly from an authenticated browser.
    """
    settings = get_settings()
    client = create_client(settings.supabase_url, settings.supabase_anon_key)
    client.postgrest.auth(user.access_token)
    return client

def get_service_client() -> Client:
    """
    Returns a Supabase client authenticated with the service-role key,
    which bypasses RLS entirely.
 
    Use ONLY for tables that are intentionally RLS-enabled-with-no-policies
    and backend-only by design (currently: vault_vectors, per ADR 0003/0006).
    Never use this for vault_entries, vault_keys, profiles, or any other
    user-owned table -- those must go through get_user_scoped_client so RLS
    stays the actual access boundary.
    """
    settings = get_settings()
    return create_client(settings.supabase_url, settings.supabase_service_role_key)
