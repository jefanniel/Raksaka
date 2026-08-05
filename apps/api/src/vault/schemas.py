from pydantic import BaseModel, Field, field_validator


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

MAX_QUERY_PROMPT_LENGTH = 500
class VaultQueryRequest(BaseModel):
    """Input for POST /vault/query (Pilar 2 semantic search).
 
    Per PRD 4.5 (anti prompt-injection intra-user): this is the only shape
    of freeform text allowed to reach the embedding engine. Length-capped
    and blank-rejected here at the API boundary, before it ever touches
    the AI router service layer.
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