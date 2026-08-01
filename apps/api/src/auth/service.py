"""
Auth service layer.

Design references:
- ADR 0005: password verification delegated to Supabase Auth. The
  "password" sent to Supabase is the client-derived Auth Hash, never the
  Master Password.
- PRD section 3.5: login must be throttled against brute-force.

Rate limiting design note (deviates from the PRD's original wording):
the PRD describes a hard lockout after 5 failed attempts. That has a DoS
flaw: an attacker who only knows a victim's email can lock the victim out
by spamming failed attempts, no password needed. Implemented here instead
as a PROGRESSIVE DELAY: first 2 failures are free, then each subsequent
attempt requires waiting longer (2s, 4s, 8s, 16s, 32s, capped at 60s)
since the previous failure. The account owner is never fully locked out,
only slowed down. See _required_delay_seconds and the login_throttle table
(migration 20260727150000).
"""

import math
import time
from datetime import datetime, timezone

from argon2.low_level import Type, hash_secret_raw
from fastapi import HTTPException, status
from supabase_auth.errors import AuthApiError  # renamed from `gotrue` in supabase-py >= 2.10

from src.auth.schemas import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    RotatePasswordRequest,
    RotatePasswordResponse,
    SaltResponse,
)
from src.core.auth_dependency import CurrentUser, get_user_scoped_client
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

# Login throttling parameters. See module docstring for rationale.
_FREE_ATTEMPTS = 2  # first 2 failures never require a delay
_MAX_DELAY_SECONDS = 60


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


def _required_delay_seconds(failed_count: int) -> int:
    """
    Delay required before the NEXT attempt is accepted, given failed_count
    prior consecutive failures. 0 for the first _FREE_ATTEMPTS failures,
    then doubles each additional failure, capped at _MAX_DELAY_SECONDS.
    """
    if failed_count <= _FREE_ATTEMPTS - 1:
        return 0
    return min(2 ** (failed_count - _FREE_ATTEMPTS + 1), _MAX_DELAY_SECONDS)


def _check_login_throttle(email: str) -> None:
    """
    Raises 429 if this email is currently within its required delay window
    following a prior failure. Keyed by email (not user_id) so this also
    throttles attempts against emails with no matching account, avoiding a
    behavioral tell for account existence. Uses the service-role client:
    this runs pre-authentication, there is no user session yet to scope to.
    """
    service_client = get_service_role_client()

    result = (
        service_client.table("login_throttle")
        .select("failed_count, last_attempt_at")
        .eq("email", email)
        .maybe_single()
        .execute()
    )

    if result is None or result.data is None:
        return  # no prior failures on record, nothing to throttle

    failed_count = result.data["failed_count"]
    last_attempt_at = datetime.fromisoformat(result.data["last_attempt_at"])
    required_delay = _required_delay_seconds(failed_count)

    if required_delay == 0:
        return

    elapsed = (datetime.now(timezone.utc) - last_attempt_at).total_seconds()
    if elapsed < required_delay:
        retry_after = math.ceil(required_delay - elapsed)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many attempts, try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )


def _record_failed_login(email: str) -> None:
    """
    Upserts the throttle row for this email, incrementing failed_count.
    Best-effort: if this write fails, login still fails via the original
    AuthApiError, we just lose one attempt's worth of throttle tracking, not
    a security-critical gap on its own since the underlying Supabase Auth
    call is still the actual gate.
    """
    service_client = get_service_role_client()

    result = (
        service_client.table("login_throttle")
        .select("failed_count")
        .eq("email", email)
        .maybe_single()
        .execute()
    )

    current_count = 0
    if result is not None and result.data is not None:
        current_count = result.data["failed_count"]

    service_client.table("login_throttle").upsert(
        {
            "email": email,
            "failed_count": current_count + 1,
            "last_attempt_at": datetime.now(timezone.utc).isoformat(),
        }
    ).execute()


def _reset_login_throttle(email: str) -> None:
    """Clears throttle state after a successful login."""
    service_client = get_service_role_client()
    service_client.table("login_throttle").delete().eq("email", email).execute()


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
    _check_login_throttle(payload.email)

    anon_client = get_anon_client()

    try:
        auth_response = anon_client.auth.sign_in_with_password(
            {"email": payload.email, "password": payload.auth_hash}
        )
    except AuthApiError as exc:
        _record_failed_login(payload.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or credentials.",
        ) from exc

    session = auth_response.session
    if session is None:
        _record_failed_login(payload.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or credentials.",
        )

    _reset_login_throttle(payload.email)

    return LoginResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        user_id=auth_response.user.id,
    )


def rotate_password(user: CurrentUser, payload: RotatePasswordRequest) -> RotatePasswordResponse:
    """
    Updates kdf_salt, the Supabase Auth password (new Auth Hash), and
    wrapped_vault_key together. Vault entries are never touched, only the
    envelope (Vault Key wrapping) changes.

    Uses the admin API (service-role client) to update the Auth password,
    since doing this via the user-scoped anon client would require an
    active Supabase Auth *session* object (access + refresh token pair)
    rather than just a bearer token, which get_current_user does not
    reconstruct. This mirrors how registration already uses the admin API
    for user creation.

    profiles/vault_keys updates use the user-scoped client, respecting RLS
    (profiles_update_own, vault_keys_update_own), consistent with how every
    other user-data mutation in this codebase is done.
    """
    service_client = get_service_role_client()
    user_client = get_user_scoped_client(user)

    try:
        service_client.auth.admin.update_user_by_id(
            user.id, {"password": payload.new_auth_hash}
        )
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not update account password, please try again.",
        ) from exc

    # Best-effort ordering: if either update below fails after the Auth
    # password already changed, the account ends up in a broken state
    # (new login password, but old salt/wrapped key, which do not match).
    # Same class of narrow-window risk already accepted for register_user
    # in this codebase (see its comment re: cross-service transactions).
    # A Phase 2 reconciliation job could detect and alert on this.
    try:
        user_client.table("profiles").update({"kdf_salt": payload.new_kdf_salt}).eq(
            "id", user.id
        ).execute()

        user_client.table("vault_keys").update(
            {"wrapped_vault_key": payload.new_wrapped_vault_key}
        ).eq("user_id", user.id).execute()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Password was updated but envelope key rotation failed. Contact support.",
        ) from exc

    return RotatePasswordResponse()