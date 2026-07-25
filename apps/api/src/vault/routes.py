"""
Vault routes: POST /vault/entries, POST /vault/query, GET /vault/retrieve/{uuid}

Design reference: ADR 0004, PRD section 7.

Critical constraint: /vault/query must NEVER return encrypted_payload, only
{uuid, category_label}. Ciphertext is only returned by /vault/retrieve,
after the client has confirmed the UUID via the HITL confirmation UI.
Every call to /vault/retrieve is logged to access_audit_log.

Phase 1 note: there is no ai_router yet, so /vault/query simply lists all of
the user's entries with their category labels (manual browse), matching the
AI_UNAVAILABLE fallback UX described in PRD section 4.2. The response shape
will not need to change when AI-assisted matching is added in Phase 2.
"""

from fastapi import APIRouter, Depends

from src.core.auth_dependency import CurrentUser, get_current_user
from src.vault.schemas import (
    VaultEntryCreateRequest,
    VaultEntryCreateResponse,
    VaultQueryResponse,
    VaultRetrieveResponse,
)
from src.vault.service import create_entry, list_entries, retrieve_entry

router = APIRouter(prefix="/vault", tags=["vault"])


@router.post("/entries", response_model=VaultEntryCreateResponse, status_code=201)
def create_vault_entry(
    payload: VaultEntryCreateRequest,
    user: CurrentUser = Depends(get_current_user),
) -> VaultEntryCreateResponse:
    return create_entry(user, payload)


@router.post("/query", response_model=VaultQueryResponse)
def query_vault(user: CurrentUser = Depends(get_current_user)) -> VaultQueryResponse:
    # Phase 1 accepts no prompt body: there is nothing to match against yet.
    # Phase 2 will add an optional {prompt} field here without breaking this
    # endpoint's contract for existing clients.
    return list_entries(user)


@router.get("/retrieve/{entry_id}", response_model=VaultRetrieveResponse)
def retrieve_vault_entry(
    entry_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> VaultRetrieveResponse:
    return retrieve_entry(user, entry_id)
