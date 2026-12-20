"""
Auth routes: /auth/register, /auth/salt, /auth/login, /auth/refresh, /auth/rotate-password.

See ADR 0005, ADR 0012, and PRD section 3.5 for the design rationale.
"""

from fastapi import APIRouter, Depends

from src.auth.schemas import (
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    RefreshResponse,
    RegisterRequest,
    RegisterResponse,
    RotatePasswordRequest,
    RotatePasswordResponse,
    SaltRequest,
    SaltResponse,
)
from src.auth.service import (
    get_salt_for_email,
    login_user,
    refresh_session,
    register_user,
    rotate_password,
)
from src.core.auth_dependency import CurrentUser, get_current_user
from src.core.rate_limit import rate_limit

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=201,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
def register(payload: RegisterRequest) -> RegisterResponse:
    return register_user(payload)


@router.post(
    "/salt",
    response_model=SaltResponse,
    dependencies=[Depends(rate_limit(max_requests=30, window_seconds=60))],
)
def get_salt(payload: SaltRequest) -> SaltResponse:
    return get_salt_for_email(payload.email)


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limit(max_requests=20, window_seconds=60))],
)
def login(payload: LoginRequest) -> LoginResponse:
    return login_user(payload)


@router.post(
    "/refresh",
    response_model=RefreshResponse,
    dependencies=[Depends(rate_limit(max_requests=30, window_seconds=60))],
)
def refresh(payload: RefreshRequest) -> RefreshResponse:
    return refresh_session(payload)


@router.post("/rotate-password", response_model=RotatePasswordResponse)
def rotate_password_route(
    payload: RotatePasswordRequest,
    user: CurrentUser = Depends(get_current_user),
) -> RotatePasswordResponse:
    return rotate_password(user, payload)
