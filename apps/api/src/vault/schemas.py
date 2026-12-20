from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from src.ai_router.schemas import MatchConfidence

MAX_QUERY_PROMPT_LENGTH = 500


class VaultEntryCreateRequest(BaseModel):
    id: UUID | None = Field(
        default=None,
        description="Optional client-generated UUID used as AES-GCM AAD input (ADR 0015).",
    )
    category_id: UUID = Field(
        ...,
        description="UUID of a row in the fixed categories table",
    )
    encrypted_payload: str = Field(
        ...,
        min_length=1,
        description="Base64-encoded ciphertext blob: [version][iv][ciphertext][authtag] (PRD 3.3, ADR 0015)",
    )


class VaultEntryCreateResponse(BaseModel):
    id: str


class VaultEntryUpdateRequest(BaseModel):
    category_id: UUID = Field(
        ...,
        description="UUID of a row in the fixed categories table",
    )
    encrypted_payload: str = Field(
        ...,
        min_length=1,
        description="Re-encrypted base64 ciphertext blob using fresh IV and v2 AAD (PRD 3.3, ADR 0015)",
    )


class VaultEntryUpdateResponse(BaseModel):
    id: str


class VaultEntryDeleteResponse(BaseModel):
    deleted: bool = True


class VaultQueryCandidate(BaseModel):
    uuid: str
    category_label: str


class VaultQueryRequest(BaseModel):
    """Input for POST /vault/query (Pillar 2 semantic search).

    Length-capped and blank-rejected at the API boundary before reaching the
    AI router service layer (PRD 4.5).
    """

    prompt: str = Field(..., min_length=1, max_length=MAX_QUERY_PROMPT_LENGTH)

    @field_validator("prompt")
    @classmethod
    def strip_and_reject_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("prompt must not be blank or whitespace-only.")
        return stripped


class VaultQueryResponse(BaseModel):
    candidates: list[VaultQueryCandidate]
    confidence: MatchConfidence | None = Field(
        default=None,
        description="Match confidence tier for semantic search results (None for manual browse).",
    )
    ai_unavailable: bool = Field(
        default=False,
        description="True when the embedding provider is unavailable and the client should fall back to GET /vault/entries (PRD 4.2).",
    )


class VaultRetrieveResponse(BaseModel):
    uuid: str
    encrypted_payload: str


class VaultKeyResponse(BaseModel):
    wrapped_vault_key: str = Field(
        ...,
        description="Base64-encoded wrapped Vault Key blob (v1 or v2 with AAD). Opaque to the server.",
    )
