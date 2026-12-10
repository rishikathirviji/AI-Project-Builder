from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedUser, create_local_access_token
from app.core.config import settings
from app.core.dependencies import get_current_user, get_user_repository
from app.db.user_repository import SQLiteUserRepository
from app.schemas.auth import (
    AuthConfigResponse,
    AuthTokenResponse,
    UserLoginRequest,
    UserProfileResponse,
    UserRegisterRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _ensure_local_auth_mode() -> None:
    if settings.is_supabase_configured:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use Supabase Auth client when Supabase is configured",
        )


@router.get("/config", response_model=AuthConfigResponse)
async def get_auth_config() -> AuthConfigResponse:
    """Return whether Supabase Auth or local dev auth is active."""
    return AuthConfigResponse(
        auth_mode="supabase" if settings.is_supabase_configured else "local"
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_user(
    payload: UserRegisterRequest,
    user_repo: SQLiteUserRepository = Depends(get_user_repository),
) -> AuthTokenResponse:
    """Register a new local development user and issue an access token."""
    _ensure_local_auth_mode()
    try:
        user = user_repo.create_user(email=payload.email, password=payload.password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    token = create_local_access_token(user_id=user.id, email=user.email)
    return AuthTokenResponse(
        access_token=token,
        user=UserProfileResponse(id=user.id, email=user.email, auth_provider="local"),
    )


@router.post("/login", response_model=AuthTokenResponse)
async def login_user(
    payload: UserLoginRequest,
    user_repo: SQLiteUserRepository = Depends(get_user_repository),
) -> AuthTokenResponse:
    """Authenticate a local development user and issue an access token."""
    _ensure_local_auth_mode()
    user = user_repo.authenticate(email=payload.email, password=payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_local_access_token(user_id=user.id, email=user.email)
    return AuthTokenResponse(
        access_token=token,
        user=UserProfileResponse(id=user.id, email=user.email, auth_provider="local"),
    )


@router.get("/me", response_model=UserProfileResponse)
async def get_current_profile(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> UserProfileResponse:
    """Return the authenticated user's profile derived from their verified token."""
    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        auth_provider=current_user.provider,
    )
