from fastapi import APIRouter, Depends

from src.core.auth_dependency import CurrentUser, get_current_user
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultKeyResponse,
    VaultQueryResponse,
    VaultRetrieveResponse,
)
from src.vault.service import create_entry, get_vault_key, list_entries, retrieve_entry

router = APIRouter(prefix="/vault", tags=["vault"])


@router.post("/entries", response_model=VaultEntryCreateResponse, status_code=201)
def create_vault_entry(
    payload: VaultEntryCreateRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultEntryCreateResponse:
    return create_entry(user, payload)


@router.post("/query", response_model=VaultQueryResponse)
def query_vault(user: CurrentUser = Depends(get_current_user)) -> VaultQueryResponse:
    return list_entries(user)


@router.get("/retrieve/{entry_id}", response_model=VaultRetrieveResponse)
def retrieve_vault_entry(
    entry_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> VaultRetrieveResponse:
    return retrieve_entry(user, entry_id)


@router.get("/keys", response_model=VaultKeyResponse)
def get_vault_keys(user: CurrentUser = Depends(get_current_user)) -> VaultKeyResponse:
    return get_vault_key(user)