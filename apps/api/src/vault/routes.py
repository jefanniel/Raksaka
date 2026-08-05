from fastapi import APIRouter, Depends

from src.core.auth_dependency import CurrentUser, get_current_user
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultKeyResponse,
    VaultQueryRequest,
    VaultQueryResponse,
    VaultRetrieveResponse,
)
from src.vault.service import create_entry, get_vault_key, list_entries, retrieve_entry, semantic_query

router = APIRouter(prefix="/vault", tags=["vault"])


@router.post("/entries", response_model=VaultEntryCreateResponse, status_code=201)
async def create_vault_entry(
    payload: VaultEntryCreateRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultEntryCreateResponse:
    return await create_entry(user, payload)


@router.get("/entries", response_model=VaultQueryResponse)
def browse_vault_entries(user: CurrentUser = Depends(get_current_user)) -> VaultQueryResponse:
    """Manual browse: lists all entries unranked. Used by the client both
    for ordinary manual browsing and as the fallback UI when POST /vault/query
    returns ai_unavailable=True (PRD 4.2)."""
    return list_entries(user)


@router.post("/query", response_model=VaultQueryResponse)
async def query_vault(
    payload: VaultQueryRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultQueryResponse:
    """Semantic search (Pilar 2): embeds payload.prompt and returns
    candidates per the 3-tier confidence threshold (PRD 4.3). Never returns
    encrypted_payload (HITL, PRD 4.4), client must call
    GET /vault/retrieve/{entry_id} after explicit user confirmation."""
    return await semantic_query(user, payload)


@router.get("/retrieve/{entry_id}", response_model=VaultRetrieveResponse)
def retrieve_vault_entry(
    entry_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> VaultRetrieveResponse:
    return retrieve_entry(user, entry_id)


@router.get("/keys", response_model=VaultKeyResponse)
def get_vault_keys(user: CurrentUser = Depends(get_current_user)) -> VaultKeyResponse:
    return get_vault_key(user)