import io
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app.schemas.codegen import GeneratedFileItem, validate_safe_relative_path
from app.schemas.workspace import (
    MAX_WORKSPACE_FILES,
    MAX_WORKSPACE_FILE_BYTES,
    MAX_WORKSPACE_TOTAL_BYTES,
    WorkspaceEntry,
    WorkspaceFileResponse,
)


class LocalWorkspaceStorage:
    """
    Isolated filesystem storage for user workspaces.

    All operations are strictly confined to `<root>/<owner_id>/<workspace_id>`
    with symlink-escape and path-traversal protection.
    """

    def __init__(self, root_dir: str) -> None:
        self.root_dir = Path(root_dir).resolve()

    def _workspace_dir(self, owner_id: str, workspace_id: str) -> Path:
        safe_owner = validate_safe_relative_path(owner_id)
        safe_ws = validate_safe_relative_path(workspace_id)
        ws_dir = (self.root_dir / safe_owner / safe_ws).resolve()
        if not ws_dir.is_relative_to(self.root_dir):
            raise ValueError("Invalid workspace boundary")
        return ws_dir

    def _resolve_safe(self, ws_dir: Path, rel_path: str) -> Path:
        safe_rel = validate_safe_relative_path(rel_path)
        current = ws_dir
        for part in safe_rel.split("/"):
            current = current / part
            if current.is_symlink():
                raise ValueError("Symlinks are not permitted inside workspaces")
        resolved = current.resolve()
        if not resolved.is_relative_to(ws_dir):
            raise ValueError("Path escapes workspace boundary")
        return resolved

    def _measure_workspace(self, ws_dir: Path) -> tuple[int, int]:
        if not ws_dir.exists():
            return 0, 0
        count = 0
        total = 0
        for item in ws_dir.rglob("*"):
            if item.is_symlink():
                continue
            if item.is_file():
                count += 1
                total += item.stat().st_size
        return count, total

    def get_stats(self, owner_id: str, workspace_id: str) -> tuple[int, int]:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        return self._measure_workspace(ws_dir)

    def import_files(
        self, owner_id: str, workspace_id: str, files: list[GeneratedFileItem]
    ) -> tuple[int, int]:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        if ws_dir.exists():
            raise FileExistsError("Target workspace directory already exists")

        if len(files) > MAX_WORKSPACE_FILES:
            raise ValueError(f"File count exceeds limit of {MAX_WORKSPACE_FILES}")

        total_bytes = sum(len(f.content.encode("utf-8")) for f in files)
        if total_bytes > MAX_WORKSPACE_TOTAL_BYTES:
            raise ValueError(
                f"Workspace size exceeds limit of {MAX_WORKSPACE_TOTAL_BYTES} bytes"
            )

        ws_dir.mkdir(parents=True, exist_ok=False)
        try:
            for item in files:
                target = self._resolve_safe(ws_dir, item.path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(item.content, encoding="utf-8")
        except Exception:
            shutil.rmtree(ws_dir, ignore_errors=True)
            raise

        return self._measure_workspace(ws_dir)

    def list_entries(
        self, owner_id: str, workspace_id: str, search: str | None = None
    ) -> list[WorkspaceEntry]:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        if not ws_dir.exists():
            return []

        term = search.strip().lower() if search and search.strip() else None
        entries: list[WorkspaceEntry] = []

        for item in sorted(ws_dir.rglob("*"), key=lambda p: p.as_posix().lower()):
            if item.is_symlink():
                continue
            rel = item.relative_to(ws_dir).as_posix()
            if term and term not in item.name.lower() and term not in rel.lower():
                continue
            stat = item.stat()
            entries.append(
                WorkspaceEntry(
                    path=rel,
                    name=item.name,
                    kind="folder" if item.is_dir() else "file",
                    size_bytes=0 if item.is_dir() else stat.st_size,
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                )
            )
        return entries

    def read_file(
        self, owner_id: str, workspace_id: str, rel_path: str
    ) -> WorkspaceFileResponse:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        target = self._resolve_safe(ws_dir, rel_path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError("File not found")

        content = target.read_text(encoding="utf-8")
        stat = target.stat()
        return WorkspaceFileResponse(
            path=validate_safe_relative_path(rel_path),
            content=content,
            size_bytes=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        )

    def create_file(
        self, owner_id: str, workspace_id: str, rel_path: str, content: str
    ) -> WorkspaceFileResponse:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        target = self._resolve_safe(ws_dir, rel_path)
        if target.exists():
            raise FileExistsError("File or folder already exists at that path")

        new_bytes = len(content.encode("utf-8"))
        if new_bytes > MAX_WORKSPACE_FILE_BYTES:
            raise ValueError(f"File exceeds limit of {MAX_WORKSPACE_FILE_BYTES} bytes")

        count, total = self._measure_workspace(ws_dir)
        if count + 1 > MAX_WORKSPACE_FILES:
            raise ValueError(f"Workspace file limit ({MAX_WORKSPACE_FILES}) reached")
        if total + new_bytes > MAX_WORKSPACE_TOTAL_BYTES:
            raise ValueError(
                f"Workspace size limit ({MAX_WORKSPACE_TOTAL_BYTES} bytes) exceeded"
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return self.read_file(owner_id, workspace_id, rel_path)

    def write_file(
        self, owner_id: str, workspace_id: str, rel_path: str, content: str
    ) -> tuple[str, WorkspaceFileResponse]:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        target = self._resolve_safe(ws_dir, rel_path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError("File not found")

        previous_content = target.read_text(encoding="utf-8")
        old_bytes = len(previous_content.encode("utf-8"))
        new_bytes = len(content.encode("utf-8"))
        if new_bytes > MAX_WORKSPACE_FILE_BYTES:
            raise ValueError(f"File exceeds limit of {MAX_WORKSPACE_FILE_BYTES} bytes")

        _, total = self._measure_workspace(ws_dir)
        if (total - old_bytes + new_bytes) > MAX_WORKSPACE_TOTAL_BYTES:
            raise ValueError(
                f"Workspace size limit ({MAX_WORKSPACE_TOTAL_BYTES} bytes) exceeded"
            )

        target.write_text(content, encoding="utf-8")
        return previous_content, self.read_file(owner_id, workspace_id, rel_path)

    def create_folder(self, owner_id: str, workspace_id: str, rel_path: str) -> str:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        target = self._resolve_safe(ws_dir, rel_path)
        if target.exists():
            raise FileExistsError("Path already exists")
        target.mkdir(parents=True, exist_ok=False)
        return validate_safe_relative_path(rel_path)

    def rename_entry(
        self, owner_id: str, workspace_id: str, old_path: str, new_path: str
    ) -> None:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        src = self._resolve_safe(ws_dir, old_path)
        dst = self._resolve_safe(ws_dir, new_path)
        if not src.exists():
            raise FileNotFoundError("Source path not found")
        if dst.exists():
            raise FileExistsError("Destination path already exists")
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)

    def delete_entry(self, owner_id: str, workspace_id: str, rel_path: str) -> None:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        target = self._resolve_safe(ws_dir, rel_path)
        if not target.exists():
            raise FileNotFoundError("Path not found")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()

    def delete_workspace_dir(self, owner_id: str, workspace_id: str) -> None:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        if ws_dir.exists():
            shutil.rmtree(ws_dir)

    def export_zip(self, owner_id: str, workspace_id: str) -> bytes:
        ws_dir = self._workspace_dir(owner_id, workspace_id)
        if not ws_dir.exists():
            raise FileNotFoundError("Workspace directory not found")

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(ws_dir.rglob("*"), key=lambda p: p.as_posix()):
                if item.is_symlink() or not item.is_file():
                    continue
                if not item.resolve().is_relative_to(ws_dir):
                    continue
                rel = item.relative_to(ws_dir).as_posix()
                zf.write(item, arcname=rel)
        return buffer.getvalue()
