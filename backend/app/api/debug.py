from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import (
    get_current_owner_id,
    get_debug_repository,
    get_workspace_repository,
    get_workspace_storage,
)
from app.core.rate_limit import enforce_ai_rate_limit
from app.db.debug_repository import SQLiteDebugRepository
from app.db.workspace_repository import SQLiteWorkspaceRepository
from app.schemas.debug import (
    DebugDiffResponse,
    DebugFindingResponse,
    DebugFixDecisionRequest,
    DebugScanRequest,
    DebugScanResponse,
)
from app.schemas.workspace import WorkspaceFileResponse
from app.services.ai_debugger import generate_fix_preview, scan_workspace
from app.services.ai_planner import AIProviderError
from app.services.workspace_storage import LocalWorkspaceStorage

router = APIRouter(prefix="/debug", tags=["debug"])


@router.post(
    "/scans",
    response_model=DebugScanResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_debug_scan(
    payload: DebugScanRequest,
    owner_id: str = Depends(get_current_owner_id),
    _: None = Depends(enforce_ai_rate_limit),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
) -> DebugScanResponse:
    """Scan supported files in an owned workspace for static and AI-assisted issues."""
    ws = ws_repo.get_workspace(workspace_id=payload.workspace_id, owner_id=owner_id)
    if ws is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    try:
        (
            provider_mode,
            provider_label,
            is_demo,
            scanned_files,
            skipped_files,
            findings,
        ) = await scan_workspace(
            storage=storage, owner_id=owner_id, workspace_id=ws.id
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return debug_repo.create_scan(
        owner_id=owner_id,
        workspace_id=ws.id,
        provider_mode=provider_mode,
        provider_label=provider_label,
        is_demo=is_demo,
        scanned_files=scanned_files,
        skipped_files=skipped_files,
        findings=findings,
    )


@router.get("/scans", response_model=list[DebugScanResponse])
async def list_debug_scans(
    workspace_id: str | None = Query(default=None, max_length=64),
    owner_id: str = Depends(get_current_owner_id),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
) -> list[DebugScanResponse]:
    """List debugging scan history owned by the authenticated user."""
    return debug_repo.list_scans(owner_id=owner_id, workspace_id=workspace_id)


@router.get("/scans/{scan_id}", response_model=DebugScanResponse)
async def get_debug_scan(
    scan_id: str,
    owner_id: str = Depends(get_current_owner_id),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
) -> DebugScanResponse:
    """Retrieve a single debugging scan and its findings."""
    scan = debug_repo.get_scan(scan_id=scan_id, owner_id=owner_id)
    if scan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Debug scan not found",
        )
    return scan


@router.get("/findings/{finding_id}", response_model=DebugFindingResponse)
async def get_debug_finding(
    finding_id: str,
    owner_id: str = Depends(get_current_owner_id),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
) -> DebugFindingResponse:
    """Retrieve details for a single debugging finding."""
    finding = debug_repo.get_finding(finding_id=finding_id, owner_id=owner_id)
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finding not found",
        )
    return finding


@router.post("/findings/{finding_id}/fix", response_model=DebugFindingResponse)
async def generate_finding_fix(
    finding_id: str,
    owner_id: str = Depends(get_current_owner_id),
    _: None = Depends(enforce_ai_rate_limit),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> DebugFindingResponse:
    """Generate a non-destructive proposed fix and diff preview for a finding."""
    finding = debug_repo.get_finding(finding_id=finding_id, owner_id=owner_id)
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finding not found",
        )

    try:
        file_obj = storage.read_file(
            owner_id=owner_id,
            workspace_id=finding.workspace_id,
            rel_path=finding.file_path,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target file not found in workspace",
        ) from exc

    try:
        proposed_code, diff_text = await generate_fix_preview(
            finding=finding, original_code=file_obj.content
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    updated = debug_repo.save_fix_preview(
        finding_id=finding.id,
        owner_id=owner_id,
        original_code=file_obj.content,
        proposed_code=proposed_code,
        diff_text=diff_text,
    )
    assert updated is not None
    return updated


@router.get("/findings/{finding_id}/diff", response_model=DebugDiffResponse)
async def get_finding_diff(
    finding_id: str,
    owner_id: str = Depends(get_current_owner_id),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
) -> DebugDiffResponse:
    """Retrieve original vs proposed code diff for a finding."""
    finding = debug_repo.get_finding(finding_id=finding_id, owner_id=owner_id)
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finding not found",
        )
    if finding.original_code is None or finding.proposed_code is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Fix preview has not been generated yet",
        )
    return DebugDiffResponse(
        finding_id=finding.id,
        file_path=finding.file_path,
        fix_status=finding.fix_status,
        original_code=finding.original_code,
        proposed_code=finding.proposed_code,
        diff_text=finding.diff_text or "",
    )


@router.post("/findings/{finding_id}/decision", response_model=DebugFindingResponse)
async def decide_finding_fix(
    finding_id: str,
    payload: DebugFixDecisionRequest,
    owner_id: str = Depends(get_current_owner_id),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
) -> DebugFindingResponse:
    """Explicitly approve or reject a generated fix preview."""
    finding = debug_repo.get_finding(finding_id=finding_id, owner_id=owner_id)
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finding not found",
        )
    if finding.proposed_code is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Generate a fix preview before approving or rejecting",
        )
    if finding.fix_status == "applied":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Fix has already been applied",
        )

    next_status = "approved" if payload.decision == "approve" else "rejected"
    updated = debug_repo.update_fix_status(
        finding_id=finding.id, owner_id=owner_id, status=next_status
    )
    assert updated is not None
    return updated


@router.post("/findings/{finding_id}/apply")
async def apply_approved_fix(
    finding_id: str,
    owner_id: str = Depends(get_current_owner_id),
    debug_repo: SQLiteDebugRepository = Depends(get_debug_repository),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> dict[str, object]:
    """Apply an explicitly approved fix after creating a Phase 6 version snapshot."""
    finding = debug_repo.get_finding(finding_id=finding_id, owner_id=owner_id)
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finding not found",
        )
    if finding.fix_status != "approved" or finding.proposed_code is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Fix must be explicitly approved before applying",
        )

    try:
        prev_content, updated_file = storage.write_file(
            owner_id=owner_id,
            workspace_id=finding.workspace_id,
            rel_path=finding.file_path,
            content=finding.proposed_code,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target file not found in workspace",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if prev_content != finding.proposed_code:
        ws_repo.add_version_snapshot(
            workspace_id=finding.workspace_id,
            owner_id=owner_id,
            file_path=finding.file_path,
            content=prev_content,
        )
    ws_repo.touch_workspace(finding.workspace_id, owner_id)

    applied_finding = debug_repo.update_fix_status(
        finding_id=finding.id, owner_id=owner_id, status="applied"
    )
    return {
        "finding": applied_finding,
        "file": WorkspaceFileResponse.model_validate(updated_file),
    }
