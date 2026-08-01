from pydantic import BaseModel, Field


class VaultEntryCreateRequest(BaseModel):
    category_id: str = Field(..., description="UUID of a row in the fixed categories table")
    encrypted_payload: str = Field(
        ...,
        description="Base64-encoded ciphertext blob: [version][iv][ciphertext][authtag], per PRD section 3.3",
    )


class VaultEntryCreateResponse(BaseModel):
    id: str


class VaultQueryCandidate(BaseModel):
    uuid: str
    category_label: str


class VaultQueryResponse(BaseModel):
    candidates: list[VaultQueryCandidate]
    ai_unavailable: bool = Field(
        True,
        description="Always true in Phase 1, there is no AI matching yet. "
        "This lets the client reuse the same manual-browse UI it will need "
        "for the real AI_UNAVAILABLE fallback in Phase 2.",
    )


class VaultRetrieveResponse(BaseModel):
    uuid: str
    encrypted_payload: str


class VaultKeyResponse(BaseModel):
    wrapped_vault_key: str = Field(
        ...,
        description="Base64-encoded, packed [iv][wrapped key] blob. "
        "Opaque to the server, only meaningful to the client's KEK.",
    )