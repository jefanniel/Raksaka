"""
Authentication dependency for protected API endpoints.

Verifies the caller's Supabase bearer token and returns a CurrentUser.
Per ADR 0013, direct PostgREST access by the `authenticated` role is revoked;
backend services use the service-role client with explicit user_id predicates
and SECURITY DEFINER RPCs as the single enforced access boundary.
"""

from dataclasses import dataclass

from fastapi import Header, HTTPException, status
from supabase import create_client
from supabase_auth.errors import AuthApiError

from src.core.config import get_settings


@dataclass
class CurrentUser:
    id: str
    email: str | None
    access_token: str


def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header.",
        )

    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header.",
        )

    settings = get_settings()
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
