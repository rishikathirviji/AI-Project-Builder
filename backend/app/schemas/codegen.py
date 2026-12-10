import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_FILES_PER_SESSION = 30
MAX_FILE_BYTES = 100_000
MAX_SESSION_BYTES = 500_000

_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*$")
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


def validate_safe_relative_path(raw_path: str) -> str:
    """Validate and normalize a relative file path, rejecting traversal and unsafe names."""
    if not raw_path or "\x00" in raw_path:
        raise ValueError("File path cannot be empty or contain null bytes")

    normalized = raw_path.strip().replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ValueError("Absolute paths are not allowed")

    if not _SAFE_PATH_RE.match(normalized):
        raise ValueError(f"Unsafe or invalid relative path: {raw_path}")

    segments = normalized.split("/")
    for seg in segments:
        if seg in ("", ".", ".."):
            raise ValueError(f"Path traversal or empty segment not allowed: {raw_path}")
        stem = seg.split(".", 1)[0].upper()
        if stem in _WINDOWS_RESERVED:
            raise ValueError(f"Reserved filename not allowed: {seg}")

    if segments[-1].lower() == ".env":
        raise ValueError("Generating .env directly is disallowed; use .env.example")

    return normalized


def validate_session_limits(files: list["GeneratedFileItem"]) -> None:
    """Enforce file count, uniqueness, and total byte size limits."""
    if not files:
        raise ValueError("At least one generated file is required")
    if len(files) > MAX_FILES_PER_SESSION:
        raise ValueError(f"Generated file count exceeds limit of {MAX_FILES_PER_SESSION}")

    seen: set[str] = set()
    total_bytes = 0
    for item in files:
        key = item.path.lower()
        if key in seen:
            raise ValueError(f"Duplicate file path: {item.path}")
        seen.add(key)
        total_bytes += len(item.content.encode("utf-8"))

    if total_bytes > MAX_SESSION_BYTES:
        raise ValueError(f"Total generated size exceeds limit of {MAX_SESSION_BYTES} bytes")


class GeneratedFileItem(BaseModel):
    """A single generated source file."""

    path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=MAX_FILE_BYTES)
    language: str = Field(default="text", min_length=1, max_length=40)

    @field_validator("path")
    @classmethod
    def check_path(cls, v: str) -> str:
        return validate_safe_relative_path(v)

    @field_validator("content")
    @classmethod
    def check_content_size(cls, v: str) -> str:
        if len(v.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds maximum size of {MAX_FILE_BYTES} bytes")
        return v


class CodeGenRequest(BaseModel):
    """Payload for generating code from a saved project plan."""

    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(min_length=1, max_length=64)
    target_scope: str = Field(min_length=2, max_length=200)
    tech_stack: list[str] = Field(min_length=1, max_length=10)

    @field_validator("target_scope")
    @classmethod
    def check_scope(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("target_scope must be at least 2 characters")
        return cleaned

    @field_validator("tech_stack")
    @classmethod
    def check_stack(cls, v: list[str]) -> list[str]:
        cleaned = [item.strip() for item in v if item.strip()]
        if not cleaned:
            raise ValueError("At least one technology is required")
        return cleaned


class CodeGenFileUpdateRequest(BaseModel):
    """Payload for editing and/or renaming a generated file."""

    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(default=None, max_length=MAX_FILE_BYTES)
    new_path: str | None = Field(default=None, min_length=1, max_length=240)

    @field_validator("new_path")
    @classmethod
    def check_new_path(cls, v: str | None) -> str | None:
        return validate_safe_relative_path(v) if v is not None else None

    @field_validator("content")
    @classmethod
    def check_content(cls, v: str | None) -> str | None:
        if v is not None and len(v.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds maximum size of {MAX_FILE_BYTES} bytes")
        return v

    @model_validator(mode="after")
    def check_any_field(self) -> "CodeGenFileUpdateRequest":
        if self.content is None and self.new_path is None:
            raise ValueError("Either content or new_path must be provided")
        return self


class CodeGenSessionResponse(BaseModel):
    """Persisted code generation session returned by the API."""

    id: str
    owner_id: str
    plan_id: str
    target_scope: str
    tech_stack: list[str]
    provider_mode: str
    provider_label: str
    is_demo: bool
    is_approved: bool
    files: list[GeneratedFileItem]
    created_at: datetime
    updated_at: datetime
