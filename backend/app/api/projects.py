from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.dependencies import get_current_owner_id, get_project_repository
from app.db.repository import ProjectRepository
from app.schemas.project import (
    ProjectCreate,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    owner_id: str = Depends(get_current_owner_id),
    repo: ProjectRepository = Depends(get_project_repository),
) -> ProjectResponse:
    """Create a new project owned by the current user."""
    return repo.create_project(owner_id=owner_id, data=payload)


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    search: str | None = Query(default=None, max_length=120),
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    owner_id: str = Depends(get_current_owner_id),
    repo: ProjectRepository = Depends(get_project_repository),
) -> list[ProjectResponse]:
    """List all projects owned by the current user, with optional search and status filter."""
    return repo.list_projects(owner_id=owner_id, search=search, status=status_filter)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    owner_id: str = Depends(get_current_owner_id),
    repo: ProjectRepository = Depends(get_project_repository),
) -> ProjectResponse:
    """Retrieve a single project by ID for the current user."""
    project = repo.get_project(project_id=project_id, owner_id=owner_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    return project


@router.put("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    payload: ProjectUpdate,
    owner_id: str = Depends(get_current_owner_id),
    repo: ProjectRepository = Depends(get_project_repository),
) -> ProjectResponse:
    """Update an existing project owned by the current user."""
    if not payload.model_dump(exclude_unset=True):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field must be provided for update",
        )
    project = repo.update_project(project_id=project_id, owner_id=owner_id, data=payload)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: str,
    owner_id: str = Depends(get_current_owner_id),
    repo: ProjectRepository = Depends(get_project_repository),
) -> Response:
    """Delete a project owned by the current user."""
    deleted = repo.delete_project(project_id=project_id, owner_id=owner_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
