from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.dependencies import (
    get_current_owner_id,
    get_plan_repository,
    get_project_repository,
)
from app.core.rate_limit import enforce_ai_rate_limit
from app.db.plan_repository import PlanRepository
from app.db.repository import ProjectRepository
from app.schemas.plan import (
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlanSaveRequest,
    PlanUpdateRequest,
    SavedPlanResponse,
)
from app.services.ai_planner import (
    AIPlannerProvider,
    AIProviderError,
    get_ai_planner_provider,
)

router = APIRouter(prefix="/plans", tags=["plans"])


def _verify_project_ownership(
    project_id: str | None,
    owner_id: str,
    project_repo: ProjectRepository,
) -> None:
    if project_id is None:
        return
    if project_repo.get_project(project_id=project_id, owner_id=owner_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Referenced project not found",
        )


@router.post("/generate", response_model=PlanGenerateResponse)
async def generate_project_plan(
    payload: PlanGenerateRequest,
    owner_id: str = Depends(get_current_owner_id),
    _: None = Depends(enforce_ai_rate_limit),
    project_repo: ProjectRepository = Depends(get_project_repository),
    provider: AIPlannerProvider = Depends(get_ai_planner_provider),
) -> PlanGenerateResponse:
    """Generate a structured 17-section development plan from a project idea."""
    _verify_project_ownership(payload.project_id, owner_id, project_repo)
    try:
        plan, provider_label, is_demo = await provider.generate_plan(
            idea=payload.idea,
            description=payload.description,
            complexity=payload.complexity,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return PlanGenerateResponse(
        provider_mode=provider.mode,
        provider_label=provider_label,
        is_demo=is_demo,
        idea=payload.idea,
        description=payload.description,
        complexity=payload.complexity,
        plan=plan,
    )


@router.post("", response_model=SavedPlanResponse, status_code=status.HTTP_201_CREATED)
async def save_project_plan(
    payload: PlanSaveRequest,
    owner_id: str = Depends(get_current_owner_id),
    project_repo: ProjectRepository = Depends(get_project_repository),
    plan_repo: PlanRepository = Depends(get_plan_repository),
) -> SavedPlanResponse:
    """Save a generated or edited development plan for the authenticated user."""
    _verify_project_ownership(payload.project_id, owner_id, project_repo)
    return plan_repo.create_plan(owner_id=owner_id, data=payload)


@router.get("", response_model=list[SavedPlanResponse])
async def list_saved_plans(
    project_id: str | None = Query(default=None, max_length=64),
    owner_id: str = Depends(get_current_owner_id),
    plan_repo: PlanRepository = Depends(get_plan_repository),
) -> list[SavedPlanResponse]:
    """List saved plans belonging to the authenticated user."""
    return plan_repo.list_plans(owner_id=owner_id, project_id=project_id)


@router.get("/{plan_id}", response_model=SavedPlanResponse)
async def get_saved_plan(
    plan_id: str,
    owner_id: str = Depends(get_current_owner_id),
    plan_repo: PlanRepository = Depends(get_plan_repository),
) -> SavedPlanResponse:
    """Retrieve a single saved plan owned by the authenticated user."""
    plan = plan_repo.get_plan(plan_id=plan_id, owner_id=owner_id)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plan not found",
        )
    return plan


@router.put("/{plan_id}", response_model=SavedPlanResponse)
async def update_saved_plan(
    plan_id: str,
    payload: PlanUpdateRequest,
    owner_id: str = Depends(get_current_owner_id),
    plan_repo: PlanRepository = Depends(get_plan_repository),
) -> SavedPlanResponse:
    """Update an existing saved plan owned by the authenticated user."""
    if not payload.model_dump(exclude_unset=True):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field must be provided for update",
        )
    plan = plan_repo.update_plan(plan_id=plan_id, owner_id=owner_id, data=payload)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plan not found",
        )
    return plan


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_saved_plan(
    plan_id: str,
    owner_id: str = Depends(get_current_owner_id),
    plan_repo: PlanRepository = Depends(get_plan_repository),
) -> Response:
    """Delete a saved plan owned by the authenticated user."""
    deleted = plan_repo.delete_plan(plan_id=plan_id, owner_id=owner_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plan not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
