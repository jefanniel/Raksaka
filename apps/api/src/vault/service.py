from fastapi import HTTPException, status

from src.ai_router.providers import EmbeddingProviderError
from src.ai_router.service import index_entry_category
from src.ai_router.service import query_vault as run_semantic_search
from src.core.auth_dependency import CurrentUser, get_service_client, get_user_scoped_client
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultKeyResponse,
    VaultQueryCandidate,
    VaultQueryRequest,
    VaultQueryResponse,
    VaultRetrieveResponse,
)


async def create_entry(user: CurrentUser, payload: VaultEntryCreateRequest) -> VaultEntryCreateResponse:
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

    entry_id = result.data[0]["id"]

    # Fetch the category label to embed. Only the label (fixed taxonomy
    # text) is ever sent to the embedding provider, never the encrypted
    # payload or any plaintext credential content.
    category_result = (
        client.table("categories")
        .select("label")
        .eq("id", payload.category_id)
        .maybe_single()
        .execute()
    )
    category_label = (
        category_result.data["label"]
        if category_result is not None and category_result.data
        else None
    )

    if category_label is not None:
        # vault_vectors has RLS enabled with no policies (ADR 0003/0006):
        # it is backend/service-role only. The user-scoped client cannot
        # write to it, so a service-role client is required here.
        service_client = get_service_client()
        try:
            await index_entry_category(entry_id, category_label, service_client)
        except EmbeddingProviderError:
            # Keep entry creation atomic: an entry that failed to index is
            # not left behind half-created. The client should retry.
            client.table("vault_entries").delete().eq("id", entry_id).execute()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI_UNAVAILABLE: could not index entry for search, please retry.",
            )

    return VaultEntryCreateResponse(id=entry_id)


def list_entries(user: CurrentUser) -> VaultQueryResponse:
    """Manual browse: lists all of the user's entries, unranked. Used by the
    client both for ordinary manual browsing and as the fallback when
    semantic_query() below returns ai_unavailable=True (PRD 4.2)."""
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


async def semantic_query(user: CurrentUser, payload: VaultQueryRequest) -> VaultQueryResponse:
    """True semantic search (Pilar 2). Embeds payload.prompt, runs cosine
    similarity search scoped to this user, applies the 3-tier confidence
    threshold (PRD 4.3), and maps the result onto the existing
    VaultQueryResponse shape (candidates + ai_unavailable), so the API
    contract's output shape does not change from Pilar 1.

    NO_MATCH and ai_unavailable both surface as an empty/ai_unavailable
    response; the client's existing fallback to manual browse (now
    GET /vault/entries) handles both cases the same way.
    """
    service_client = get_service_client()

    result = await run_semantic_search(payload.prompt, user.id, service_client)

    candidates = [
        VaultQueryCandidate(uuid=c.uuid, category_label=c.category_label)
        for c in result.candidates
    ]
    return VaultQueryResponse(candidates=candidates, ai_unavailable=result.ai_unavailable)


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