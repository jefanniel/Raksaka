from uuid import UUID

from fastapi import HTTPException, status

from src.ai_router.service import query_vault as run_semantic_search
from src.core.auth_dependency import CurrentUser
from src.core.supabase_client import get_service_role_client
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultEntryDeleteResponse,
    VaultEntryUpdateRequest,
    VaultEntryUpdateResponse,
    VaultKeyResponse,
    VaultQueryCandidate,
    VaultQueryRequest,
    VaultQueryResponse,
    VaultRetrieveResponse,
)


def create_entry(
    user: CurrentUser,
    payload: VaultEntryCreateRequest,
) -> VaultEntryCreateResponse:
    """Creates a vault entry without any embedding-provider dependency (ADR 0014).

    Uses service_role with explicit user_id scoping per ADR 0013.
    """
    service_client = get_service_role_client()

    category_check = (
        service_client.table("categories")
        .select("id")
        .eq("id", str(payload.category_id))
        .maybe_single()
        .execute()
    )
    if category_check is None or category_check.data is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid category_id.",
        )

    row_to_insert: dict[str, str] = {
        "user_id": user.id,
        "category_id": str(payload.category_id),
        "encrypted_payload": payload.encrypted_payload,
    }
    if payload.id is not None:
        row_to_insert["id"] = str(payload.id)

    try:
        result = service_client.table("vault_entries").insert(row_to_insert).execute()
    except Exception as exc:
        if "duplicate key" in str(exc).lower() or "23505" in str(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An entry with this ID already exists.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not create entry.",
        ) from exc

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not create entry, check that category_id is valid.",
        )

    return VaultEntryCreateResponse(id=str(result.data[0]["id"]))


def list_entries(user: CurrentUser) -> VaultQueryResponse:
    """Manual browse: lists all of the user's entries unranked (ADR 0007)."""
    service_client = get_service_role_client()

    result = (
        service_client.table("vault_entries")
        .select("id, categories(label)")
        .eq("user_id", user.id)
        .execute()
    )

    candidates = [
        VaultQueryCandidate(
            uuid=str(row["id"]),
            category_label=row["categories"]["label"],
        )
        for row in (result.data or [])
    ]
    return VaultQueryResponse(candidates=candidates, confidence=None, ai_unavailable=False)


async def semantic_query(
    user: CurrentUser,
    payload: VaultQueryRequest,
) -> VaultQueryResponse:
    """Pillar 2 semantic search over user-populated categories (ADR 0014)."""
    service_client = get_service_role_client()

    result = await run_semantic_search(payload.prompt, UUID(user.id), service_client)

    candidates = [
        VaultQueryCandidate(uuid=c.uuid, category_label=c.category_label)
        for c in result.candidates
    ]
    return VaultQueryResponse(
        candidates=candidates,
        confidence=result.confidence,
        ai_unavailable=result.ai_unavailable,
    )


def retrieve_entry(user: CurrentUser, entry_id: UUID) -> VaultRetrieveResponse:
    """Atomically fetches an owned entry and writes its RETRIEVE audit log row."""
    service_client = get_service_role_client()

    result = service_client.rpc(
        "retrieve_vault_entry_audited",
        {"p_user_id": user.id, "p_entry_id": str(entry_id)},
    ).execute()

    rows = result.data or []
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entry not found.",
        )

    row = rows[0]
    return VaultRetrieveResponse(
        uuid=str(row["id"]),
        encrypted_payload=row["encrypted_payload"],
    )


def update_entry(
    user: CurrentUser,
    entry_id: UUID,
    payload: VaultEntryUpdateRequest,
) -> VaultEntryUpdateResponse:
    """Validates category_id and atomically updates an owned entry with an UPDATE audit row."""
    service_client = get_service_role_client()

    category_check = (
        service_client.table("categories")
        .select("id")
        .eq("id", str(payload.category_id))
        .maybe_single()
        .execute()
    )
    if category_check is None or category_check.data is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid category_id.",
        )

    result = service_client.rpc(
        "update_vault_entry_audited",
        {
            "p_user_id": user.id,
            "p_entry_id": str(entry_id),
            "p_category_id": str(payload.category_id),
            "p_encrypted_payload": payload.encrypted_payload,
        },
    ).execute()

    rows = result.data or []
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entry not found.",
        )

    return VaultEntryUpdateResponse(id=str(rows[0]["id"]))


def delete_entry(user: CurrentUser, entry_id: UUID) -> VaultEntryDeleteResponse:
    """Atomically logs a DELETE audit row and deletes an owned entry."""
    service_client = get_service_role_client()

    result = service_client.rpc(
        "delete_vault_entry_audited",
        {"p_user_id": user.id, "p_entry_id": str(entry_id)},
    ).execute()

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entry not found.",
        )

    return VaultEntryDeleteResponse(deleted=True)


def get_vault_key(user: CurrentUser) -> VaultKeyResponse:
    """Returns the caller's wrapped_vault_key (explicitly scoped by user_id)."""
    service_client = get_service_role_client()

    result = (
        service_client.table("vault_keys")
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
