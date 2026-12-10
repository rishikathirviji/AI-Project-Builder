import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.dependencies import (
    get_codegen_repository,
    get_current_owner_id,
    get_workspace_repository,
    get_workspace_storage,
)
from app.db.codegen_repository import CodeGenRepository
from app.db.workspace_repository import SQLiteWorkspaceRepository, WorkspaceRecord
from app.schemas.codegen import validate_safe_relative_path
from app.schemas.workspace import (
    FileVersionResponse,
    WorkspaceEntry,
    WorkspaceFileCreateRequest,
    WorkspaceFileResponse,
    WorkspaceFileUpdateRequest,
    WorkspaceFolderCreateRequest,
    WorkspaceImportRequest,
    WorkspaceRenameRequest,
    WorkspaceResponse,
)
from app.services.workspace_storage import LocalWorkspaceStorage

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

# In-memory cache of (owner_id, workspace_id) -> (file_count, total_bytes)
# Avoids N+1 recursive Storage listings on GET /api/workspaces.
_WORKSPACE_STATS_CACHE: dict[tuple[str, str], tuple[int, int]] = {}


def _to_workspace_response(
    record: WorkspaceRecord,
    storage: LocalWorkspaceStorage,
    compute_live_stats: bool = True,
) -> WorkspaceResponse:
    cache_key = (record.owner_id, record.id)
    if compute_live_stats:
        stats = storage.get_stats(record.owner_id, record.id)
        _WORKSPACE_STATS_CACHE[cache_key] = stats
    else:
        stats = _WORKSPACE_STATS_CACHE.get(cache_key, (0, 0))
    file_count, total_bytes = stats
    return WorkspaceResponse(
        id=record.id,
        owner_id=record.owner_id,
        session_id=record.session_id,
        name=record.name,
        file_count=file_count,
        total_bytes=total_bytes,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _require_owned_workspace(
    workspace_id: str,
    owner_id: str,
    ws_repo: SQLiteWorkspaceRepository,
) -> WorkspaceRecord:
    record = ws_repo.get_workspace(workspace_id=workspace_id, owner_id=owner_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )
    return record


@router.post(
    "/import",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_codegen_to_workspace(
    payload: WorkspaceImportRequest,
    owner_id: str = Depends(get_current_owner_id),
    codegen_repo: CodeGenRepository = Depends(get_codegen_repository),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> WorkspaceResponse:
    """Import an approved code generation session into a new isolated workspace."""
    session = codegen_repo.get_session(session_id=payload.session_id, owner_id=owner_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation session not found",
        )
    if not session.is_approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Generation session must be approved before importing to a workspace",
        )

    workspace_id = str(uuid.uuid4())
    workspace_name = payload.name or session.target_scope

    try:
        storage.import_files(
            owner_id=owner_id, workspace_id=workspace_id, files=session.files
        )
    except FileExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    record = ws_repo.create_workspace(
        owner_id=owner_id,
        session_id=session.id,
        name=workspace_name,
        workspace_id=workspace_id,
    )
    return _to_workspace_response(record, storage)


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> list[WorkspaceResponse]:
    """List all workspaces owned by the authenticated user."""
    records = ws_repo.list_workspaces(owner_id=owner_id)
    return [
        _to_workspace_response(r, storage, compute_live_stats=False)
        for r in records
    ]


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: str,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> WorkspaceResponse:
    """Retrieve metadata for a single owned workspace."""
    record = _require_owned_workspace(workspace_id, owner_id, ws_repo)
    return _to_workspace_response(record, storage)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: str,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> Response:
    """Delete an owned workspace and its isolated files."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    storage.delete_workspace_dir(owner_id=owner_id, workspace_id=workspace_id)
    ws_repo.delete_workspace(workspace_id=workspace_id, owner_id=owner_id)
    _WORKSPACE_STATS_CACHE.pop((owner_id, workspace_id), None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{workspace_id}/entries", response_model=list[WorkspaceEntry])
async def list_workspace_entries(
    workspace_id: str,
    search: str | None = Query(default=None, max_length=120),
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> list[WorkspaceEntry]:
    """List folders and files inside an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    return storage.list_entries(
        owner_id=owner_id, workspace_id=workspace_id, search=search
    )


@router.get("/{workspace_id}/file", response_model=WorkspaceFileResponse)
async def read_workspace_file(
    workspace_id: str,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> WorkspaceFileResponse:
    """Read a file inside an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        return storage.read_file(
            owner_id=owner_id, workspace_id=workspace_id, rel_path=path
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.post(
    "/{workspace_id}/file",
    response_model=WorkspaceFileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workspace_file(
    workspace_id: str,
    payload: WorkspaceFileCreateRequest,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> WorkspaceFileResponse:
    """Create a new file inside an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        created = storage.create_file(
            owner_id=owner_id,
            workspace_id=workspace_id,
            rel_path=payload.path,
            content=payload.content,
        )
    except FileExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    ws_repo.touch_workspace(workspace_id, owner_id)
    return created


@router.put("/{workspace_id}/file", response_model=WorkspaceFileResponse)
async def update_workspace_file(
    workspace_id: str,
    payload: WorkspaceFileUpdateRequest,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> WorkspaceFileResponse:
    """Save edits to a file and store a version snapshot of its previous content."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        safe_path = validate_safe_relative_path(path)
        prev_content, updated = storage.write_file(
            owner_id=owner_id,
            workspace_id=workspace_id,
            rel_path=safe_path,
            content=payload.content,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    if prev_content != payload.content:
        ws_repo.add_version_snapshot(
            workspace_id=workspace_id,
            owner_id=owner_id,
            file_path=safe_path,
            content=prev_content,
        )
    ws_repo.touch_workspace(workspace_id, owner_id)
    return updated


@router.post("/{workspace_id}/folder", status_code=status.HTTP_201_CREATED)
async def create_workspace_folder(
    workspace_id: str,
    payload: WorkspaceFolderCreateRequest,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> dict[str, str]:
    """Create a folder inside an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        created_path = storage.create_folder(
            owner_id=owner_id, workspace_id=workspace_id, rel_path=payload.path
        )
    except FileExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    ws_repo.touch_workspace(workspace_id, owner_id)
    return {"path": created_path}


@router.post("/{workspace_id}/rename")
async def rename_workspace_entry(
    workspace_id: str,
    payload: WorkspaceRenameRequest,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> dict[str, str]:
    """Rename or move a file or folder inside an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        storage.rename_entry(
            owner_id=owner_id,
            workspace_id=workspace_id,
            old_path=payload.old_path,
            new_path=payload.new_path,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except FileExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    ws_repo.touch_workspace(workspace_id, owner_id)
    return {"old_path": payload.old_path, "new_path": payload.new_path}


@router.delete("/{workspace_id}/entry", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace_entry(
    workspace_id: str,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> Response:
    """Delete a file or folder inside an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        storage.delete_entry(
            owner_id=owner_id, workspace_id=workspace_id, rel_path=path
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    ws_repo.touch_workspace(workspace_id, owner_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{workspace_id}/versions", response_model=list[FileVersionResponse])
async def list_file_versions(
    workspace_id: str,
    path: str = Query(..., min_length=1, max_length=240),
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
) -> list[FileVersionResponse]:
    """List saved version snapshots for a file in an owned workspace."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        safe_path = validate_safe_relative_path(path)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return ws_repo.list_versions(
        workspace_id=workspace_id, owner_id=owner_id, file_path=safe_path
    )


@router.post(
    "/{workspace_id}/versions/{version_id}/restore",
    response_model=WorkspaceFileResponse,
)
async def restore_file_version(
    workspace_id: str,
    version_id: str,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> WorkspaceFileResponse:
    """Restore an earlier file version snapshot (saving current content first)."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    version = ws_repo.get_version(
        version_id=version_id, workspace_id=workspace_id, owner_id=owner_id
    )
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File version not found",
        )

    try:
        prev_content, restored = storage.write_file(
            owner_id=owner_id,
            workspace_id=workspace_id,
            rel_path=version.file_path,
            content=version.content,
        )
    except FileNotFoundError:
        restored = storage.create_file(
            owner_id=owner_id,
            workspace_id=workspace_id,
            rel_path=version.file_path,
            content=version.content,
        )
        prev_content = None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    if prev_content is not None and prev_content != version.content:
        ws_repo.add_version_snapshot(
            workspace_id=workspace_id,
            owner_id=owner_id,
            file_path=version.file_path,
            content=prev_content,
        )
    ws_repo.touch_workspace(workspace_id, owner_id)
    return restored


@router.get("/{workspace_id}/download")
async def download_workspace_zip(
    workspace_id: str,
    owner_id: str = Depends(get_current_owner_id),
    ws_repo: SQLiteWorkspaceRepository = Depends(get_workspace_repository),
    storage: LocalWorkspaceStorage = Depends(get_workspace_storage),
) -> Response:
    """Export an owned workspace as a ZIP archive."""
    _require_owned_workspace(workspace_id, owner_id, ws_repo)
    try:
        data = storage.export_zip(owner_id=owner_id, workspace_id=workspace_id)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc

    short_id = workspace_id.split("-", 1)[0]
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="workspace-{short_id}.zip"'
        },
    )
