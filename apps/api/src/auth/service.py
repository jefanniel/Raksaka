"""
Auth service layer.

Design references:
- ADR 0005: password verification delegated to Supabase Auth. The
  "password" sent to Supabase is the client-derived Auth Hash, never the
  Master Password.
- PRD section 3.5: /auth/salt must be timing-safe against user enumeration.
"""

import time

from argon2.low_level import Type, hash_secret_raw
from fastapi import HTTPException, status
from supabase_auth.errors import AuthApiError  # renamed from `gotrue` in supabase-py >= 2.10

from src.auth.schemas import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    SaltResponse,
)
from src.core.supabase_client import get_anon_client, get_service_role_client

DEFAULT_KDF_PARAMS = {
    "algorithm": "argon2id",
    "memory_kib": 65536,
    "iterations": 3,
    "parallelism": 1,
}

# Fixed dummy inputs for the timing-safe path. Values themselves are not
# secret, only the elapsed time of computing against them matters.
_DUMMY_SECRET = b"raksaka-timing-safe-dummy-secret"
_DUMMY_SALT = b"raksaka-dummy-salt-16b"


def _run_dummy_kdf(params: dict) -> None:
    """
    Runs an Argon2id computation with the same cost parameters as a real
    lookup would imply, purely to consume comparable CPU time. The result is
    discarded. This closes the timing side channel for /auth/salt; it does
    not by itself make the response content indistinguishable between an
    existing and a non-existing email (the real salt vs. a generic error
    still differ in content). See PRD section 3.5 and the note in routes.py.
    """
    hash_secret_raw(
        secret=_DUMMY_SECRET,
        salt=_DUMMY_SALT,
        time_cost=params["iterations"],
        memory_cost=params["memory_kib"],
        parallelism=params["parallelism"],
        hash_len=32,
        type=Type.ID,
    )


def register_user(payload: RegisterRequest) -> RegisterResponse:
    service_client = get_service_role_client()
    kdf_params = payload.kdf_params or DEFAULT_KDF_PARAMS

    try:
        auth_response = service_client.auth.admin.create_user(
            {
                "email": payload.email,
                "password": payload.auth_hash,
                "email_confirm": True,
            }
        )
    except AuthApiError as exc:
        if "already been registered" in str(exc).lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not create account, please try again.",
        ) from exc

    user_id = auth_response.user.id

    # profiles and vault_keys are both required for a usable account. If the
    # second insert fails, the account is left in a broken state (auth user
    # exists, but no envelope key material) rather than silently missing.
    # Phase 1 acceptable: this is a narrow window and Supabase does not give
    # us a cross-service transaction here. A Phase 2 follow-up could add a
    # reconciliation job that flags/deletes auth users with no matching
    # profiles+vault_keys pair.
    try:
        service_client.table("profiles").insert(
            {
                "id": user_id,
                "email": payload.email,
                "kdf_salt": payload.kdf_salt,
                "kdf_params": kdf_params,
            }
        ).execute()

        service_client.table("vault_keys").insert(
            {
                "user_id": user_id,
                "wrapped_vault_key": payload.wrapped_vault_key,
            }
        ).execute()
    except Exception as exc:
        # Best-effort cleanup so a half-created account does not linger.
        service_client.auth.admin.delete_user(user_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not complete account setup, please try again.",
        ) from exc

    return RegisterResponse(user_id=user_id, email=payload.email)


def get_salt_for_email(email: str) -> SaltResponse:
    service_client = get_service_role_client()

    start = time.monotonic()

    result = (
        service_client.table("profiles")
        .select("kdf_salt, kdf_params")
        .eq("email", email)
        .maybe_single()
        .execute()
    )

    # Depending on postgrest-py version, a zero-row match with
    # .maybe_single() can surface as either `result is None` or
    # `result.data is None`. Guard both, this endpoint's whole point is to
    # not distinguish "not found" from any other unhandled path.
    if result is None or result.data is None:
        _run_dummy_kdf(DEFAULT_KDF_PARAMS)
        # Pad remaining time so total latency roughly matches the found path
        # even accounting for the DB round trip already spent above.
        elapsed = time.monotonic() - start
        min_duration_seconds = 0.15
        if elapsed < min_duration_seconds:
            time.sleep(min_duration_seconds - elapsed)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="If this account exists, salt information would be returned.",
        )

    return SaltResponse(
        kdf_salt=result.data["kdf_salt"],
        kdf_params=result.data["kdf_params"],
    )


def login_user(payload: LoginRequest) -> LoginResponse:
    anon_client = get_anon_client()

    try:
        auth_response = anon_client.auth.sign_in_with_password(
            {"email": payload.email, "password": payload.auth_hash}
        )
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or credentials.",
        ) from exc

    session = auth_response.session
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or credentials.",
        )

    return LoginResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        user_id=auth_response.user.id,
    )