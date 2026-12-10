from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectStatus(str, Enum):
    """Supported lifecycle statuses for a project."""

    PLANNING = "Planning"
    IN_PROGRESS = "In Progress"
    COMPLETED = "Completed"


def _normalize_required_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty or whitespace")
    return cleaned


def _normalize_tech_stack(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in values:
        token = item.strip()
        if not token:
            continue
        key = token.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(token)
    if not cleaned:
        raise ValueError("tech_stack must include at least one technology")
    if len(cleaned) > 20:
        raise ValueError("tech_stack cannot exceed 20 items")
    return cleaned


class ProjectCreate(BaseModel):
    """Payload for creating a new project."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: Annotated[str, Field(min_length=1, max_length=4000)]
    category: Annotated[str, Field(min_length=1, max_length=80)]
    tech_stack: Annotated[list[str], Field(min_length=1, max_length=20)]
    status: ProjectStatus = ProjectStatus.PLANNING

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _normalize_required_text(v, "name")

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str) -> str:
        return _normalize_required_text(v, "description")

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        return _normalize_required_text(v, "category")

    @field_validator("tech_stack")
    @classmethod
    def validate_tech_stack(cls, v: list[str]) -> list[str]:
        return _normalize_tech_stack(v)


class ProjectUpdate(BaseModel):
    """Payload for updating an existing project."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str | None, Field(default=None, min_length=1, max_length=120)]
    description: Annotated[str | None, Field(default=None, min_length=1, max_length=4000)]
    category: Annotated[str | None, Field(default=None, min_length=1, max_length=80)]
    tech_stack: Annotated[list[str] | None, Field(default=None, min_length=1, max_length=20)]
    status: ProjectStatus | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        return _normalize_required_text(v, "name") if v is not None else None

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str | None) -> str | None:
        return _normalize_required_text(v, "description") if v is not None else None

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str | None) -> str | None:
        return _normalize_required_text(v, "category") if v is not None else None

    @field_validator("tech_stack")
    @classmethod
    def validate_tech_stack(cls, v: list[str] | None) -> list[str] | None:
        return _normalize_tech_stack(v) if v is not None else None


class ProjectResponse(BaseModel):
    """Serialized project record returned by the API."""

    id: str
    owner_id: str
    name: str
    description: str
    category: str
    tech_stack: list[str]
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime
