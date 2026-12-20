"""
Export schemas (Pilar 3: Multi-Platform Distributor).

Design references:
- ADR 0008: the export flow is split into two calls, request_nonce (issues
  a single-use nonce over a batch of entry_ids) and retrieve_batch (claims
  the nonce and returns ciphertext for the whole batch, all-or-nothing).
- PRD section 5.2/5.3: the nonce only needs to cover one backend round
  trip; PDF rendering, encryption, OAuth, and upload happen entirely
  client-side afterward with no further backend involvement.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

# PRD does not set a hard cap on export batch size. Left unbounded, this
# is both a DoS surface on request-nonce and not meaningful in the
# point-of-no-return UX. Chosen conservatively; revisit if real usage
# needs a higher ceiling.
MAX_EXPORT_ENTRIES = 200

# 2-minute nonce lifetime per ADR 0008. Deliberately tight: the nonce only
# needs to cover retrieve_batch, one fast round trip, not the slower
# client-side render/encrypt/upload sequence that follows it.
NONCE_TTL_SECONDS = 120


class ExportRequestNonceRequest(BaseModel):
    entry_ids: list[UUID] = Field(..., min_length=1, max_length=MAX_EXPORT_ENTRIES)

    @field_validator("entry_ids")
    @classmethod
    def no_duplicate_entry_ids(cls, v: list[UUID]) -> list[UUID]:
        if len(v) != len(set(v)):
            raise ValueError("entry_ids must not contain duplicates")
        return v


class ExportRequestNonceResponse(BaseModel):
    nonce: str
    expires_at: datetime


class ExportRetrieveBatchRequest(BaseModel):
    # Nonces are generated server-side via secrets.token_urlsafe(32); a
    # generous but bounded max_length rejects garbage input before it ever
    # reaches the database.
    nonce: str = Field(..., min_length=1, max_length=256)


class ExportedEntry(BaseModel):
    entry_id: UUID
    encrypted_payload: str


class ExportRetrieveBatchResponse(BaseModel):
    entries: list[ExportedEntry]