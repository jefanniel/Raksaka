"""
Export routes (Pillar 3: Multi-Platform Distributor).

Thin routing layer delegating all validation and business logic to
src/export/service.py.
"""

from fastapi import APIRouter, Depends

from src.core.auth_dependency import CurrentUser, get_current_user
from src.export.schemas import (
    ExportRequestNonceRequest,
    ExportRequestNonceResponse,
    ExportRetrieveBatchRequest,
    ExportRetrieveBatchResponse,
)
from src.export.service import request_nonce, retrieve_batch

router = APIRouter(prefix="/export", tags=["export"])


@router.post("/request-nonce", response_model=ExportRequestNonceResponse)
def export_request_nonce(
    payload: ExportRequestNonceRequest,
    user: CurrentUser = Depends(get_current_user),
) -> ExportRequestNonceResponse:
    return request_nonce(user, payload.entry_ids)


@router.post("/retrieve-batch", response_model=ExportRetrieveBatchResponse)
def export_retrieve_batch(
    payload: ExportRetrieveBatchRequest,
    user: CurrentUser = Depends(get_current_user),
) -> ExportRetrieveBatchResponse:
    return retrieve_batch(user, payload.nonce)
