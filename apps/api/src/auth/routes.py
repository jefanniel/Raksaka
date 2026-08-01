"""
Auth routes: /auth/register, /auth/salt, /auth/login

See ADR 0005 and PRD section 3.5 for the design rationale. Business logic
lives in service.py, this file only wires HTTP to it.

Known limitation, worth tracking: /auth/salt is timing-safe (a non-existent
email triggers a dummy Argon2id computation plus padding so latency roughly
matches the found path), but its response content still differs (200+salt
vs 404) between an existing and non-existing account. This closes the
timing side channel specifically, it does not make the endpoint fully
enumeration-proof. Hardening this further to always return 200 with a
deterministic fake salt for unknown emails is a reasonable Phase 2 follow-up
if this becomes a concern.
"""

from fastapi import APIRouter

from src.auth.schemas import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    SaltRequest,
    SaltResponse,
)
from src.auth.service import get_salt_for_email, login_user, register_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=RegisterResponse, status_code=201)
def register(payload: RegisterRequest) -> RegisterResponse:
    return register_user(payload)


@router.post("/salt", response_model=SaltResponse)
def get_salt(payload: SaltRequest) -> SaltResponse:
    return get_salt_for_email(payload.email)


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest) -> LoginResponse:
    return login_user(payload)

from fastapi import Depends  # add to existing import if not already there

from src.auth.schemas import RotatePasswordRequest, RotatePasswordResponse  # add to existing import block
from src.auth.service import rotate_password  # add to existing import block
from src.core.auth_dependency import CurrentUser, get_current_user  # new import


@router.post("/rotate-password", response_model=RotatePasswordResponse)
def rotate_password_route(
    payload: RotatePasswordRequest,
    user: CurrentUser = Depends(get_current_user),
) -> RotatePasswordResponse:
    return rotate_password(user, payload)