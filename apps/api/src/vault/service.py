from fastapi import HTTPException, status

from src.core.auth_dependency import CurrentUser, get_user_scoped_client
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultKeyResponse,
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

    if result is None or result.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entry not found.",
        )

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


def get_vault_key(user: CurrentUser) -> VaultKeyResponse:
    """
    Returns the current user's wrapped_vault_key so the client can unwrap
    the Vault Key using the KEK it derived at login. Uses the user-scoped
    client, so RLS already restricts this to the caller's own row, there is
    no need for an explicit ownership check here.
    """
    client = get_user_scoped_client(user)

    result = (
        client.table("vault_keys")
        .select("wrapped_vault_key")
        .eq("user_id", user.id)
        .maybe_single()
        .execute()
    )

    if result is None or result.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vault key not found for this account.",
        )

    return VaultKeyResponse(wrapped_vault_key=result.data["wrapped_vault_key"])