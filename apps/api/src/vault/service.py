"""
Vault service layer.

All functions here take a CurrentUser and operate through a user-scoped,
RLS-respecting Supabase client, never the service-role client. See
src/core/auth_dependency.py.
"""

from fastapi import HTTPException, status

from src.core.auth_dependency import CurrentUser, get_user_scoped_client
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultQueryCandidate,
    VaultQueryResponse,
    VaultRetrieveResponse,
)


def create_entry(user: CurrentUser, payload: VaultEntryCreateRequest) -> VaultEntryCreateResponse:
    client = get_user_scoped_client(user)

    result = (
        client.table("vault_entries")
        .insert(
            {
                "user_id": user.id,
                "category_id": payload.category_id,
                "encrypted_payload": payload.encrypted_payload,
            }
        )
        .execute()
    )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not create entry, check that category_id is valid.",
        )

    return VaultEntryCreateResponse(id=result.data[0]["id"])


def list_entries(user: CurrentUser) -> VaultQueryResponse:
    """
    Phase 1: no AI matching yet. Returns every entry belonging to the user
    with its category label, letting the client render a manual browse list.
    This is intentionally the same response shape the AI_UNAVAILABLE fallback
    will use in Phase 2, so the client UI does not need to change later.
    """
    client = get_user_scoped_client(user)

    result = (
        client.table("vault_entries")
        .select("id, categories(label)")
        .execute()
    )

    candidates = [
        VaultQueryCandidate(uuid=row["id"], category_label=row["categories"]["label"])
        for row in result.data
    ]
    return VaultQueryResponse(candidates=candidates, ai_unavailable=True)


def retrieve_entry(user: CurrentUser, entry_id: str) -> VaultRetrieveResponse:
    client = get_user_scoped_client(user)

    result = (
        client.table("vault_entries")
        .select("id, encrypted_payload")
        .eq("id", entry_id)
        .maybe_single()
        .execute()
    )

    # Depending on postgrest-py version, a zero-row match with
    # .maybe_single() can surface as either `result is None` or
    # `result.data is None`. Guard both, since relying on only one shape
    # crashes with AttributeError on the other.
    if result is None or result.data is None:
        # RLS means this also covers "exists but belongs to someone else",
        # which is exactly the behavior we want: no distinction between
        # not-found and not-yours is leaked to the caller.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entry not found.",
        )

    # Audit trail: every actual retrieval is logged, queries/listing are not.
    client.table("access_audit_log").insert(
        {
            "user_id": user.id,
            "entry_id": entry_id,
            "action": "RETRIEVE",
        }
    ).execute()

    return VaultRetrieveResponse(
        uuid=result.data["id"],
        encrypted_payload=result.data["encrypted_payload"],
    )