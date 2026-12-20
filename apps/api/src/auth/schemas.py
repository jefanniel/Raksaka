"""
Request/response schemas for the auth module.

Important: `auth_hash` fields always refer to the client-derived Auth Hash
(Argon2id + HKDF output), never the user's raw Master Password. The backend
must never receive or log the Master Password itself.
"""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

MIN_KDF_MEMORY_KIB = 65536
MAX_KDF_MEMORY_KIB = 1048576
MIN_KDF_ITERATIONS = 3
MAX_KDF_ITERATIONS = 20
MIN_KDF_PARALLELISM = 1
MAX_KDF_PARALLELISM = 16


def _normalize_email(value: str) -> str:
    return value.strip().lower()


class KdfParams(BaseModel):
    algorithm: Literal["argon2id"] = "argon2id"
    memory_kib: int = Field(
        default=MIN_KDF_MEMORY_KIB,
        ge=MIN_KDF_MEMORY_KIB,
        le=MAX_KDF_MEMORY_KIB,
    )
    iterations: int = Field(
        default=MIN_KDF_ITERATIONS,
        ge=MIN_KDF_ITERATIONS,
        le=MAX_KDF_ITERATIONS,
    )
    parallelism: int = Field(
        default=MIN_KDF_PARALLELISM,
        ge=MIN_KDF_PARALLELISM,
        le=MAX_KDF_PARALLELISM,
    )


class RegisterRequest(BaseModel):
    email: EmailStr
    kdf_salt: str = Field(
        ...,
        min_length=32,
        max_length=128,
        description="Hex-encoded salt (at least 16 random bytes) generated client-side",
    )
    auth_hash: str = Field(
        ...,
        min_length=32,
        max_length=256,
        description="Client-derived Auth Hash, used as the Supabase Auth password",
    )
    wrapped_vault_key: str = Field(
        ...,
        min_length=1,
        description="Base64-encoded wrapped Vault Key (DEK), encrypted client-side by the KEK (ADR 0001, ADR 0015).",
    )
    kdf_params: KdfParams | None = Field(
        default=None,
        description="Optional Argon2id parameters (must meet minimum security floors).",
    )

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return _normalize_email(value) if isinstance(value, str) else value


class RegisterResponse(BaseModel):
    user_id: str
    email: EmailStr


class SaltRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return _normalize_email(value) if isinstance(value, str) else value


class SaltResponse(BaseModel):
    kdf_salt: str
    kdf_params: KdfParams


class LoginRequest(BaseModel):
    email: EmailStr
    auth_hash: str = Field(
        ...,
        min_length=32,
        max_length=256,
        description="Client-derived Auth Hash, sent as the Supabase Auth password",
    )

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return _normalize_email(value) if isinstance(value, str) else value


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    user_id: str


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=1, max_length=2048)


class RefreshResponse(BaseModel):
    access_token: str
    refresh_token: str
    user_id: str


class RotatePasswordRequest(BaseModel):
    current_auth_hash: str = Field(
        ...,
        min_length=32,
        max_length=256,
        description="Client-derived Auth Hash from the CURRENT password, verified before rotating.",
    )
    new_kdf_salt: str = Field(
        ...,
        min_length=32,
        max_length=128,
        description="Freshly generated hex salt, client-side",
    )
    new_auth_hash: str = Field(
        ...,
        min_length=32,
        max_length=256,
        description="Client-derived Auth Hash from the NEW password, becomes the new Supabase Auth password",
    )
    new_wrapped_vault_key: str = Field(
        ...,
        min_length=1,
        description="Vault Key re-wrapped with the new KEK and new v2 AAD (old KEK unwraps, new KEK wraps). Vault entries are untouched.",
    )


class RotatePasswordResponse(BaseModel):
    success: bool = True
