import io
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.dependencies import (
    get_codegen_repository,
    get_current_owner_id,
    get_plan_repository,
)
from app.core.rate_limit import enforce_ai_rate_limit
from app.db.codegen_repository import CodeGenRepository
from app.db.plan_repository import PlanRepository
from app.schemas.codegen import (
    CodeGenFileUpdateRequest,
    CodeGenRequest,
    CodeGenSessionResponse,
    GeneratedFileItem,
    validate_safe_relative_path,
)
from app.services.ai_codegen import (
    AICodeGenProvider,
    get_ai_codegen_provider,
)
from app.services.ai_planner import AIProviderError

router = APIRouter(prefix="/codegen", tags=["codegen"])


@router.post(
    "/generate",
    response_model=CodeGenSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_code_session(
    payload: CodeGenRequest,
    owner_id: str = Depends(get_current_owner_id),
    _: None = Depends(enforce_ai_rate_limit),
    plan_repo: PlanRepository = Depends(get_plan_repository),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
    provider: AICodeGenProvider = Depends(get_ai_codegen_provider),
) -> CodeGenSessionResponse:
    """Generate source files from a saved plan owned by the authenticated user."""
    plan = plan_repo.get_plan(plan_id=payload.plan_id, owner_id=owner_id)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved plan not found",
        )

    try:
        files, provider_label, is_demo = await provider.generate_code(
            plan=plan,
            target_scope=payload.target_scope,
            tech_stack=payload.tech_stack,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return codegen_repo.create_session(
        owner_id=owner_id,
        plan_id=payload.plan_id,
        target_scope=payload.target_scope,
        tech_stack=payload.tech_stack,
        provider_mode=provider.mode,
        provider_label=provider_label,
        is_demo=is_demo,
        files=files,
    )


@router.get("/sessions", response_model=list[CodeGenSessionResponse])
async def list_codegen_sessions(
    plan_id: str | None = Query(default=None, max_length=64),
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> list[CodeGenSessionResponse]:
    """List code generation sessions owned by the authenticated user."""
    return codegen_repo.list_sessions(owner_id=owner_id, plan_id=plan_id)


@router.get("/sessions/{session_id}", response_model=CodeGenSessionResponse)
async def get_codegen_session(
    session_id: str,
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> CodeGenSessionResponse:
    """Retrieve a single code generation session owned by the user."""
    session = codegen_repo.get_session(session_id=session_id, owner_id=owner_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )
    return session


@router.get("/sessions/{session_id}/files", response_model=GeneratedFileItem)
async def get_generated_file(
    session_id: str,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> GeneratedFileItem:
    """Retrieve a single generated file from an owned session."""
    try:
        safe_path = validate_safe_relative_path(path)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    session = codegen_repo.get_session(session_id=session_id, owner_id=owner_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )

    match = next((f for f in session.files if f.path == safe_path), None)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated file not found",
        )
    return match


@router.put("/sessions/{session_id}/files", response_model=CodeGenSessionResponse)
async def update_generated_file(
    session_id: str,
    payload: CodeGenFileUpdateRequest,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> CodeGenSessionResponse:
    """Edit content or rename a generated file inside an owned session."""
    try:
        safe_path = validate_safe_relative_path(path)
        updated = codegen_repo.update_file(
            session_id=session_id,
            owner_id=owner_id,
            file_path=safe_path,
            content=payload.content,
            new_path=payload.new_path,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )
    return updated


@router.delete("/sessions/{session_id}/files", response_model=CodeGenSessionResponse)
async def delete_generated_file(
    session_id: str,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> CodeGenSessionResponse:
    """Delete a generated file from an owned session."""
    try:
        safe_path = validate_safe_relative_path(path)
        updated = codegen_repo.delete_file(
            session_id=session_id,
            owner_id=owner_id,
            file_path=safe_path,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )
    return updated


@router.post("/sessions/{session_id}/approve", response_model=CodeGenSessionResponse)
async def approve_codegen_session(
    session_id: str,
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> CodeGenSessionResponse:
    """Mark a generation session as explicitly approved for ZIP export."""
    session = codegen_repo.approve_session(session_id=session_id, owner_id=owner_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_codegen_session(
    session_id: str,
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> Response:
    """Delete a code generation session owned by the authenticated user."""
    deleted = codegen_repo.delete_session(session_id=session_id, owner_id=owner_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions/{session_id}/download")
async def download_approved_zip(
    session_id: str,
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
) -> Response:
    """Export an approved code generation session as an in-memory ZIP archive."""
    session = codegen_repo.get_session(session_id=session_id, owner_id=owner_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )

    if not session.is_approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Generation session must be approved before ZIP export",
        )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in session.files:
            safe_arcname = validate_safe_relative_path(item.path)
            zf.writestr(safe_arcname, item.content)

    short_id = session.id.split("-", 1)[0]
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="ai-project-{short_id}.zip"'
        },
    )
