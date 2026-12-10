from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.codegen import validate_safe_relative_path

MAX_WORKSPACE_FILES = 100
MAX_WORKSPACE_FILE_BYTES = 200_000
MAX_WORKSPACE_TOTAL_BYTES = 2_000_000
MAX_VERSIONS_PER_FILE = 10


class WorkspaceImportRequest(BaseModel):
    """Payload for importing an approved codegen session into a workspace."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Workspace name cannot be empty")
        return cleaned


class WorkspaceFileCreateRequest(BaseModel):
    """Payload for creating a new file in a workspace."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=240)
    content: str = Field(default="", max_length=MAX_WORKSPACE_FILE_BYTES)

    @field_validator("path")
    @classmethod
    def check_path(cls, v: str) -> str:
        return validate_safe_relative_path(v)

    @field_validator("content")
    @classmethod
    def check_size(cls, v: str) -> str:
        if len(v.encode("utf-8")) > MAX_WORKSPACE_FILE_BYTES:
            raise ValueError(f"File exceeds limit of {MAX_WORKSPACE_FILE_BYTES} bytes")
        return v


class WorkspaceFolderCreateRequest(BaseModel):
    """Payload for creating a new folder in a workspace."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=240)

    @field_validator("path")
    @classmethod
    def check_path(cls, v: str) -> str:
        return validate_safe_relative_path(v)


class WorkspaceFileUpdateRequest(BaseModel):
    """Payload for saving edited file content."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(max_length=MAX_WORKSPACE_FILE_BYTES)

    @field_validator("content")
    @classmethod
    def check_size(cls, v: str) -> str:
        if len(v.encode("utf-8")) > MAX_WORKSPACE_FILE_BYTES:
            raise ValueError(f"File exceeds limit of {MAX_WORKSPACE_FILE_BYTES} bytes")
        return v


class WorkspaceRenameRequest(BaseModel):
    """Payload for renaming/moving a file or folder inside a workspace."""

    model_config = ConfigDict(extra="forbid")

    old_path: str = Field(min_length=1, max_length=240)
    new_path: str = Field(min_length=1, max_length=240)

    @field_validator("old_path", "new_path")
    @classmethod
    def check_paths(cls, v: str) -> str:
        return validate_safe_relative_path(v)


class WorkspaceEntry(BaseModel):
    """A file or folder inside a workspace (never exposes server paths)."""

    path: str
    name: str
    kind: Literal["file", "folder"]
    size_bytes: int
    modified_at: datetime


class WorkspaceResponse(BaseModel):
    """Workspace metadata returned by the API."""

    id: str
    owner_id: str
    session_id: str
    name: str
    file_count: int
    total_bytes: int
    created_at: datetime
    updated_at: datetime


class WorkspaceFileResponse(BaseModel):
    """File content and metadata inside a workspace."""

    path: str
    content: str
    size_bytes: int
    modified_at: datetime


class FileVersionResponse(BaseModel):
    """Saved version snapshot metadata for a workspace file."""

    id: str
    workspace_id: str
    file_path: str
    size_bytes: int
    created_at: datetime
