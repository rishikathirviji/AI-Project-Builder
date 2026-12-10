from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_email(value: str) -> str:
    cleaned = value.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        raise ValueError("Please enter a valid email address")
    if len(cleaned) > 254:
        raise ValueError("Email address is too long")
    return cleaned


class UserRegisterRequest(BaseModel):
    """Payload for registering a new user in local dev mode."""

    model_config = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)


class UserLoginRequest(BaseModel):
    """Payload for logging in with email and password in local dev mode."""

    model_config = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _validate_email(v)


class UserProfileResponse(BaseModel):
    """Authenticated user profile returned by the API."""

    id: str
    email: str | None = None
    auth_provider: Literal["supabase", "local"]


class AuthTokenResponse(BaseModel):
    """Access token and user profile returned on login/registration."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserProfileResponse


class AuthConfigResponse(BaseModel):
    """Public authentication mode configuration."""

    auth_mode: Literal["supabase", "local"]
