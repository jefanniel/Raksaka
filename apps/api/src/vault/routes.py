from uuid import UUID

from fastapi import APIRouter, Depends

from src.core.auth_dependency import CurrentUser, get_current_user
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultEntryDeleteResponse,
    VaultEntryUpdateRequest,
    VaultEntryUpdateResponse,
    VaultKeyResponse,
    VaultQueryRequest,
    VaultQueryResponse,
    VaultRetrieveResponse,
)
from src.vault.service import (
    create_entry,
    delete_entry,
    get_vault_key,
    list_entries,
    retrieve_entry,
    semantic_query,
    update_entry,
)

router = APIRouter(prefix="/vault", tags=["vault"])


@router.post("/entries", response_model=VaultEntryCreateResponse, status_code=201)
def create_vault_entry(
    payload: VaultEntryCreateRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultEntryCreateResponse:
    return create_entry(user, payload)


@router.get("/entries", response_model=VaultQueryResponse)
def browse_vault_entries(
    user: CurrentUser = Depends(get_current_user),
) -> VaultQueryResponse:
    """Manual browse: lists all entries unranked (ADR 0007)."""
    return list_entries(user)


@router.post("/query", response_model=VaultQueryResponse)
async def query_vault(
    payload: VaultQueryRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultQueryResponse:
    """Semantic search (Pillar 2): returns candidates and confidence tier, never
    ciphertext (HITL, PRD 4.4 / ADR 0004)."""
    return await semantic_query(user, payload)


@router.get("/retrieve/{entry_id}", response_model=VaultRetrieveResponse)
def retrieve_vault_entry(
    entry_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> VaultRetrieveResponse:
    return retrieve_entry(user, entry_id)


@router.patch("/entries/{entry_id}", response_model=VaultEntryUpdateResponse)
def update_vault_entry(
    entry_id: UUID,
    payload: VaultEntryUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultEntryUpdateResponse:
    return update_entry(user, entry_id, payload)


@router.delete("/entries/{entry_id}", response_model=VaultEntryDeleteResponse)
def delete_vault_entry(
    entry_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> VaultEntryDeleteResponse:
    return delete_entry(user, entry_id)


@router.get("/keys", response_model=VaultKeyResponse)
def get_vault_keys(
    user: CurrentUser = Depends(get_current_user),
) -> VaultKeyResponse:
    return get_vault_key(user)
