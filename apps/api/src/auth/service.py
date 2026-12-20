"""
Auth service layer.

Design references:
- ADR 0005: password verification delegated to Supabase Auth. The
  "password" sent to Supabase is the client-derived Auth Hash, never the
  Master Password.
- ADR 0012: progressive login delay throttling (instead of a DoS-prone hard
  lockout) and deterministic HMAC fake salts for unknown emails on /auth/salt
  (replacing the flawed dummy-Argon2 timing oracle).
- ADR 0013: direct PostgREST access is revoked; mutations use service_role
  and SECURITY DEFINER RPCs.
"""

import hashlib
import hmac
import logging
import math
from datetime import datetime, timezone

from fastapi import HTTPException, status
from supabase_auth.errors import AuthApiError

from src.auth.schemas import (
    KdfParams,
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    RefreshResponse,
    RegisterRequest,
    RegisterResponse,
    RotatePasswordRequest,
    RotatePasswordResponse,
    SaltResponse,
)
from src.core.auth_dependency import CurrentUser
from src.core.config import get_settings
from src.core.supabase_client import get_anon_client, get_service_role_client

logger = logging.getLogger(__name__)

DEFAULT_KDF_PARAMS = KdfParams()

# Progressive login throttling parameters (ADR 0012).
_FREE_ATTEMPTS = 2
_MAX_DELAY_SECONDS = 60


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _fake_salt_for_email(email: str) -> str:
    """
    Computes a deterministic, indistinguishable 16-byte hex salt for an
    unregistered email so POST /auth/salt always returns HTTP 200 with a
    consistent salt shape and does not leak account existence (ADR 0012).
    """
    secret = get_settings().get_salt_hmac_secret()
    digest = hmac.new(secret, email.encode("utf-8"), hashlib.sha256).hexdigest()
    return digest[:32]


def _required_delay_seconds(failed_count: int) -> int:
    """
    Delay required before the next attempt is accepted, given failed_count
    prior consecutive failures. 0 for the first _FREE_ATTEMPTS failures,
    then doubles each additional failure, capped at _MAX_DELAY_SECONDS.
    """
    if failed_count <= _FREE_ATTEMPTS - 1:
        return 0
    return min(2 ** (failed_count - _FREE_ATTEMPTS + 1), _MAX_DELAY_SECONDS)


def _check_login_throttle(email: str) -> None:
    normalized = _normalize_email(email)
    service_client = get_service_role_client()

    result = (
        service_client.table("login_throttle")
        .select("failed_count, last_attempt_at")
        .eq("email", normalized)
        .maybe_single()
        .execute()
    )

    if result is None or result.data is None:
        return

    failed_count = result.data["failed_count"]
    last_attempt_at = datetime.fromisoformat(result.data["last_attempt_at"])
    if last_attempt_at.tzinfo is None:
        last_attempt_at = last_attempt_at.replace(tzinfo=timezone.utc)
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
    """Atomically increments the throttle counter via record_failed_login RPC."""
    normalized = _normalize_email(email)
    service_client = get_service_role_client()
    service_client.rpc("record_failed_login", {"p_email": normalized}).execute()


def _reset_login_throttle(email: str) -> None:
    normalized = _normalize_email(email)
    service_client = get_service_role_client()
    service_client.table("login_throttle").delete().eq("email", normalized).execute()


def register_user(payload: RegisterRequest) -> RegisterResponse:
    service_client = get_service_role_client()
    normalized_email = _normalize_email(payload.email)
    kdf_params = (payload.kdf_params or DEFAULT_KDF_PARAMS).model_dump()

    try:
        auth_response = service_client.auth.admin.create_user(
            {
                "email": normalized_email,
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

    try:
        service_client.table("profiles").insert(
            {
                "id": user_id,
                "email": normalized_email,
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
        try:
            service_client.auth.admin.delete_user(user_id)
        except Exception:
            logger.exception("Failed to roll back auth user %s after registration error", user_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not complete account setup, please try again.",
        ) from exc

    return RegisterResponse(user_id=user_id, email=normalized_email)


def get_salt_for_email(email: str) -> SaltResponse:
    """
    Returns the account's KDF salt and parameters, or a deterministic HMAC
    fake salt + default parameters with HTTP 200 when no account exists
    (ADR 0012). Avoids both status-code and dummy-Argon2 timing oracles.
    """
    normalized_email = _normalize_email(email)
    service_client = get_service_role_client()

    result = (
        service_client.table("profiles")
        .select("kdf_salt, kdf_params")
        .eq("email", normalized_email)
        .maybe_single()
        .execute()
    )

    if result is None or result.data is None:
        return SaltResponse(
            kdf_salt=_fake_salt_for_email(normalized_email),
            kdf_params=DEFAULT_KDF_PARAMS,
        )

    return SaltResponse(
        kdf_salt=result.data["kdf_salt"],
        kdf_params=KdfParams(**result.data["kdf_params"]),
    )


def login_user(payload: LoginRequest) -> LoginResponse:
    normalized_email = _normalize_email(payload.email)
    _check_login_throttle(normalized_email)

    anon_client = get_anon_client()

    try:
        auth_response = anon_client.auth.sign_in_with_password(
            {"email": normalized_email, "password": payload.auth_hash}
        )
    except AuthApiError as exc:
        _record_failed_login(normalized_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or credentials.",
        ) from exc

    session = auth_response.session
    if session is None:
        _record_failed_login(normalized_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or credentials.",
        )

    _reset_login_throttle(normalized_email)

    return LoginResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        user_id=auth_response.user.id,
    )


def refresh_session(payload: RefreshRequest) -> RefreshResponse:
    anon_client = get_anon_client()

    try:
        auth_response = anon_client.auth.refresh_session(payload.refresh_token)
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        ) from exc

    session = auth_response.session
    user = auth_response.user
    if session is None or user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    return RefreshResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        user_id=user.id,
    )


def rotate_password(user: CurrentUser, payload: RotatePasswordRequest) -> RotatePasswordResponse:
    """
    Verifies the user's current Auth Hash, atomically updates profiles.kdf_salt
    and vault_keys (wrapped_vault_key, key_version, rotated_at) via the
    rotate_user_envelope RPC, updates the Supabase Auth password, and revokes
    existing sessions. Vault entries are never touched.
    """
    if not user.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account email is required to verify password rotation.",
        )

    normalized_email = _normalize_email(user.email)
    _check_login_throttle(normalized_email)

    anon_client = get_anon_client()
    try:
        verify_response = anon_client.auth.sign_in_with_password(
            {"email": normalized_email, "password": payload.current_auth_hash}
        )
    except AuthApiError as exc:
        _record_failed_login(normalized_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current master password is incorrect.",
        ) from exc

    if verify_response.session is None:
        _record_failed_login(normalized_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current master password is incorrect.",
        )

    _reset_login_throttle(normalized_email)

    service_client = get_service_role_client()

    # Snapshot previous envelope values for best-effort rollback if the
    # cross-service Auth password update fails after the DB transaction commits.
    old_profile = (
        service_client.table("profiles")
        .select("kdf_salt")
        .eq("id", user.id)
        .maybe_single()
        .execute()
    )
    old_key = (
        service_client.table("vault_keys")
        .select("wrapped_vault_key, key_version, rotated_at")
        .eq("user_id", user.id)
        .maybe_single()
        .execute()
    )
    if (
        old_profile is None
        or old_profile.data is None
        or old_key is None
        or old_key.data is None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account envelope material not found.",
        )

    try:
        service_client.rpc(
            "rotate_user_envelope",
            {
                "p_user_id": user.id,
                "p_new_kdf_salt": payload.new_kdf_salt,
                "p_new_wrapped_vault_key": payload.new_wrapped_vault_key,
            },
        ).execute()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not rotate envelope key material, please try again.",
        ) from exc

    try:
        service_client.auth.admin.update_user_by_id(
            user.id, {"password": payload.new_auth_hash}
        )
    except AuthApiError as exc:
        # Roll back envelope metadata so the account stays unlockable with
        # the unchanged Auth password.
        try:
            service_client.table("profiles").update(
                {"kdf_salt": old_profile.data["kdf_salt"]}
            ).eq("id", user.id).execute()
            service_client.table("vault_keys").update(
                {
                    "wrapped_vault_key": old_key.data["wrapped_vault_key"],
                    "key_version": old_key.data["key_version"],
                    "rotated_at": old_key.data["rotated_at"],
                }
            ).eq("user_id", user.id).execute()
        except Exception:
            logger.exception(
                "Failed to roll back envelope for user %s after Auth password update error",
                user.id,
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not update account password, please try again.",
        ) from exc

    # Best-effort revocation of all active sessions for this user.
    try:
        service_client.auth.admin.sign_out(user.access_token, scope="global")
    except Exception:
        logger.warning("Global sign-out after password rotation failed for user %s", user.id)

    return RotatePasswordResponse()
