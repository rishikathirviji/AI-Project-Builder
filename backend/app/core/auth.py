import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Literal

import httpx
import jwt
from fastapi import HTTPException, status

from app.core.config import settings

_ASYMMETRIC_ALGS = ("ES256", "RS256")


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified user identity derived from a Bearer token."""

    id: str
    email: str | None
    provider: Literal["supabase", "local"]


def create_local_access_token(user_id: str, email: str) -> str:
    """Create a signed HS256 JWT for local development authentication."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "aud": "authenticated",
        "iat": now,
        "exp": now + timedelta(minutes=settings.auth_token_expire_minutes),
    }
    return jwt.encode(payload, settings.effective_local_auth_secret, algorithm="HS256")


def _unauthorized(detail: str = "Invalid or expired authentication token") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    """Return a cached PyJWKClient for Supabase asymmetric key verification."""
    return jwt.PyJWKClient(
        jwks_url,
        cache_keys=True,
        lifespan=3600,
        timeout=5,
    )


def _extract_user(payload: dict, provider: Literal["supabase", "local"]) -> AuthenticatedUser:
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id.strip():
        raise _unauthorized()
    email = payload.get("email")
    return AuthenticatedUser(
        id=user_id,
        email=email if isinstance(email, str) else None,
        provider=provider,
    )


async def _verify_supabase_jwks(token: str) -> AuthenticatedUser:
    jwks_url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    client = _get_jwks_client(jwks_url)
    try:
        signing_key = await asyncio.to_thread(client.get_signing_key_from_jwt, token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=list(_ASYMMETRIC_ALGS),
            audience="authenticated",
        )
    except (jwt.PyJWTError, Exception) as exc:
        raise _unauthorized() from exc
    return _extract_user(payload, "supabase")


async def verify_access_token(token: str) -> AuthenticatedUser:
    """Verify a Supabase (JWKS / legacy HS256 / Auth API) or local dev Bearer token."""
    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg")
    except jwt.PyJWTError:
        alg = None

    # 1. Supabase asymmetric JWKS verification (ES256 / RS256)
    if settings.supabase_url.strip() and alg in _ASYMMETRIC_ALGS:
        return await _verify_supabase_jwks(token)

    # 2. Legacy Supabase symmetric HS256 verification (only when explicitly configured)
    if settings.supabase_jwt_secret.strip() and alg == "HS256":
        try:
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret.strip(),
                algorithms=["HS256"],
                audience="authenticated",
            )
        except jwt.PyJWTError as exc:
            raise _unauthorized() from exc
        return _extract_user(payload, "supabase")

    # 3. Supabase Auth API fallback when Supabase is configured without matching local/JWKS key
    if settings.is_supabase_configured:
        if alg == "HS256":
            raise _unauthorized("Legacy HS256 token rejected: SUPABASE_JWT_SECRET is not configured")
        url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
        headers = {
            "apikey": settings.supabase_anon_key,
            "Authorization": f"Bearer {token}",
        }
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise _unauthorized("Unable to verify token with Supabase") from exc

        if response.status_code != status.HTTP_200_OK:
            raise _unauthorized()

        data = response.json()
        user_id = data.get("id")
        if not isinstance(user_id, str) or not user_id.strip():
            raise _unauthorized()
        email = data.get("email")
        return AuthenticatedUser(
            id=user_id,
            email=email if isinstance(email, str) else None,
            provider="supabase",
        )

    # 4. Local development fallback when Supabase is not configured
    if settings.supabase_jwt_secret.strip():
        raise _unauthorized()

    try:
        payload = jwt.decode(
            token,
            settings.effective_local_auth_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except jwt.PyJWTError as exc:
        raise _unauthorized() from exc

    return _extract_user(payload, "local")
