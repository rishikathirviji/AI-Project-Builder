from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProjectComplexity = Literal["Beginner", "Intermediate", "Advanced"]


def _strip_required(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty")
    return cleaned


class PlanMilestone(BaseModel):
    """A development milestone with concrete tasks."""

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    tasks: list[str] = Field(min_length=1, max_length=20)


class PlanTaskItem(BaseModel):
    """An actionable checklist item tied to a milestone."""

    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    milestone: str = Field(min_length=1, max_length=200)
    completed: bool = False


class PlanSections(BaseModel):
    """Complete 17-section structured development plan."""

    project_overview: str = Field(min_length=1)
    problem_statement: str = Field(min_length=1)
    proposed_solution: str = Field(min_length=1)
    target_users: list[str] = Field(min_length=1)
    core_features: list[str] = Field(min_length=1)
    optional_features: list[str] = Field(min_length=1)
    recommended_tech_stack: list[str] = Field(min_length=1)
    frontend_architecture: str = Field(min_length=1)
    backend_architecture: str = Field(min_length=1)
    database_design: str = Field(min_length=1)
    api_endpoint_suggestions: list[str] = Field(min_length=1)
    folder_structure: str = Field(min_length=1)
    development_milestones: list[PlanMilestone] = Field(min_length=1)
    task_checklist: list[PlanTaskItem] = Field(min_length=1)
    testing_strategy: str = Field(min_length=1)
    deployment_suggestions: str = Field(min_length=1)
    potential_challenges: list[str] = Field(min_length=1)


class PlanGenerateRequest(BaseModel):
    """Input payload for generating a project development plan."""

    model_config = ConfigDict(extra="forbid")

    project_id: str | None = Field(default=None, max_length=64)
    idea: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    complexity: ProjectComplexity = "Intermediate"

    @field_validator("idea")
    @classmethod
    def validate_idea(cls, v: str) -> str:
        return _strip_required(v, "idea")

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str) -> str:
        return _strip_required(v, "description")


class PlanGenerateResponse(BaseModel):
    """Generated plan response including provider metadata."""

    provider_mode: str
    provider_label: str
    is_demo: bool
    idea: str
    description: str
    complexity: ProjectComplexity
    plan: PlanSections


class PlanSaveRequest(BaseModel):
    """Payload for saving a generated or edited project plan."""

    model_config = ConfigDict(extra="forbid")

    project_id: str | None = Field(default=None, max_length=64)
    idea: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    complexity: ProjectComplexity = "Intermediate"
    provider_mode: str = Field(min_length=1, max_length=50)
    is_demo: bool = False
    plan: PlanSections

    @field_validator("idea")
    @classmethod
    def validate_idea(cls, v: str) -> str:
        return _strip_required(v, "idea")

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str) -> str:
        return _strip_required(v, "description")


class PlanUpdateRequest(BaseModel):
    """Payload for updating an existing saved plan."""

    model_config = ConfigDict(extra="forbid")

    idea: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=10, max_length=4000)
    complexity: ProjectComplexity | None = None
    plan: PlanSections | None = None


class SavedPlanResponse(BaseModel):
    """Persisted project plan returned by the API."""

    id: str
    owner_id: str
    project_id: str | None
    idea: str
    description: str
    complexity: ProjectComplexity
    provider_mode: str
    is_demo: bool
    plan: PlanSections
    created_at: datetime
    updated_at: datetime
