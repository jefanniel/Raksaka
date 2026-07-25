"""
Request/response schemas for the auth module.

Important: `auth_hash` fields below refer to the client-derived Auth Hash
(Argon2id + HKDF output), never the user's raw Master Password. The backend
must never receive or log the Master Password itself.
"""

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    kdf_salt: str = Field(..., description="Base64/hex-encoded salt generated client-side")
    auth_hash: str = Field(..., description="Client-derived Auth Hash, used as the Supabase Auth password")
    wrapped_vault_key: str = Field(
        ...,
        description="Base64-encoded DEK (Vault Key), generated client-side and encrypted by the KEK. "
        "Required per ADR 0001, without this the account has no envelope key material and cannot store credentials.",
    )
    kdf_params: dict | None = Field(
        default=None,
        description="Optional override of default Argon2id parameters, versioned for future migration",
    )


class RegisterResponse(BaseModel):
    user_id: str
    email: EmailStr


class SaltRequest(BaseModel):
    email: EmailStr


class SaltResponse(BaseModel):
    kdf_salt: str
    kdf_params: dict


class LoginRequest(BaseModel):
    email: EmailStr
    auth_hash: str = Field(..., description="Client-derived Auth Hash, sent as the Supabase Auth password")


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    user_id: str
