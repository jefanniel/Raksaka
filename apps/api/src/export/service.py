"""
Export service layer (Pillar 3: Multi-Platform Distributor).

Design references:
- ADR 0008: nonce consumption is one atomic claim (`claim_export_nonce` RPC),
  not a validate-then-update sequence.
- ADR 0013: direct PostgREST access is revoked; all DB reads/writes use the
  service-role client with explicit user_id scoping.
- PRD section 5.3 (Strict Manual Retry): a claimed nonce that fails to
  resolve all entry_ids remains used=true and writes zero audit rows.
"""

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status

from src.core.auth_dependency import CurrentUser
from src.core.supabase_client import get_service_role_client
from src.export.schemas import (
    NONCE_TTL_SECONDS,
    ExportedEntry,
    ExportRequestNonceResponse,
    ExportRetrieveBatchResponse,
)


def _generate_nonce() -> str:
    return secrets.token_urlsafe(32)


def request_nonce(user: CurrentUser, entry_ids: list[UUID]) -> ExportRequestNonceResponse:
    """Validates ownership of every entry_id, then issues a single-use nonce."""
    service_client = get_service_role_client()
    ids_str = [str(entry_id) for entry_id in entry_ids]

    owned = (
        service_client.table("vault_entries")
        .select("id")
        .in_("id", ids_str)
        .eq("user_id", user.id)
        .execute()
    )
    owned_ids = {str(row["id"]) for row in (owned.data or [])}
    if owned_ids != set(ids_str):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more entries do not exist or are not owned by this account.",
        )

    nonce = _generate_nonce()
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=NONCE_TTL_SECONDS)

    service_client.table("export_nonces").insert(
        {
            "nonce": nonce,
            "user_id": user.id,
            "entry_ids": ids_str,
            "expires_at": expires_at.isoformat(),
            "used": False,
        }
    ).execute()

    return ExportRequestNonceResponse(nonce=nonce, expires_at=expires_at)


def retrieve_batch(user: CurrentUser, nonce: str) -> ExportRetrieveBatchResponse:
    """Atomically claims the nonce via claim_export_nonce(), then fetches all
    covered ciphertexts and writes one EXPORT audit row per entry."""
    service_client = get_service_role_client()

    claim = service_client.rpc(
        "claim_export_nonce", {"p_nonce": nonce, "p_user_id": user.id}
    ).execute()

    entry_ids = claim.data
    if not entry_ids:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This export session is invalid or has expired. Please restart the export.",
        )

    rows = (
        service_client.table("vault_entries")
        .select("id, encrypted_payload")
        .in_("id", entry_ids)
        .eq("user_id", user.id)
        .execute()
    )
    row_data = rows.data or []

    if len(row_data) != len(entry_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more entries in this export are no longer available. Please restart the export.",
        )

    audit_rows = [
        {
            "user_id": user.id,
            "entry_id": row["id"],
            "action": "EXPORT",
            "export_nonce": nonce,
        }
        for row in row_data
    ]
    service_client.table("access_audit_log").insert(audit_rows).execute()

    return ExportRetrieveBatchResponse(
        entries=[
            ExportedEntry(entry_id=row["id"], encrypted_payload=row["encrypted_payload"])
            for row in row_data
        ]
    )
