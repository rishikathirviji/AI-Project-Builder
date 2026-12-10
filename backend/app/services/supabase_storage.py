import io
import zipfile
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from app.schemas.codegen import GeneratedFileItem, validate_safe_relative_path
from app.schemas.workspace import (
    MAX_WORKSPACE_FILES,
    MAX_WORKSPACE_FILE_BYTES,
    MAX_WORKSPACE_TOTAL_BYTES,
    WorkspaceEntry,
    WorkspaceFileResponse,
)

_FOLDER_MARKER = ".keep"


class StorageServiceError(Exception):
    """Raised when cloud storage fails or is unreachable."""


class SupabaseWorkspaceStorage:
    """
    Private Supabase Storage adapter for user workspaces.

    All objects are strictly confined to `<owner_id>/<workspace_id>/<rel_path>`
    inside a private bucket (`workspaces`), using backend-only service-role auth.
    """

    def __init__(self, supabase_url: str, service_role_key: str, bucket: str) -> None:
        self.base_url = supabase_url.rstrip("/")
        self.bucket = bucket
        self._headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
        }
        self._client = httpx.Client(
            timeout=15.0,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    def close(self) -> None:
        """Close the persistent HTTP client pool."""
        self._client.close()

    def _object_key(self, owner_id: str, workspace_id: str, rel_path: str) -> str:
        safe_owner = validate_safe_relative_path(owner_id)
        safe_ws = validate_safe_relative_path(workspace_id)
        safe_rel = validate_safe_relative_path(rel_path)
        return f"{safe_owner}/{safe_ws}/{safe_rel}"

    def _prefix(self, owner_id: str, workspace_id: str) -> str:
        safe_owner = validate_safe_relative_path(owner_id)
        safe_ws = validate_safe_relative_path(workspace_id)
        return f"{safe_owner}/{safe_ws}"

    def _list_raw_objects(self, prefix: str) -> list[dict]:
        """Recursively list objects under `<owner_id>/<workspace_id>`."""
        collected: list[dict] = []

        def _walk(sub_prefix: str) -> None:
            url = f"{self.base_url}/storage/v1/object/list/{self.bucket}"
            try:
                res = self._client.post(
                    url,
                    headers={**self._headers, "Content-Type": "application/json"},
                    json={"prefix": sub_prefix, "limit": 1000, "offset": 0},
                )
            except httpx.HTTPError as exc:
                raise StorageServiceError("Unable to reach Supabase Storage") from exc
            if res.status_code != 200:
                raise StorageServiceError(
                    f"Supabase Storage list failed ({res.status_code})"
                )

            for item in res.json():
                name = item.get("name", "")
                if not name:
                    continue
                full_key = f"{sub_prefix}/{name}" if sub_prefix else name
                if item.get("id") is None:
                    # Folder entry in Supabase Storage list API
                    _walk(full_key)
                else:
                    collected.append({**item, "_full_key": full_key})

        _walk(prefix)
        return collected

    def _download_bytes(self, key: str) -> bytes:
        encoded = quote(key, safe="/")
        url = f"{self.base_url}/storage/v1/object/{self.bucket}/{encoded}"
        try:
            res = self._client.get(url, headers=self._headers)
        except httpx.HTTPError as exc:
            raise StorageServiceError("Unable to reach Supabase Storage") from exc
        if res.status_code == 404:
            raise FileNotFoundError("File not found")
        if res.status_code != 200:
            raise StorageServiceError(
                f"Supabase Storage download failed ({res.status_code})"
            )
        return res.content

    def _upload_bytes(self, key: str, data: bytes, upsert: bool) -> None:
        encoded = quote(key, safe="/")
        url = f"{self.base_url}/storage/v1/object/{self.bucket}/{encoded}"
        headers = {
            **self._headers,
            "Content-Type": "text/plain; charset=utf-8",
            "x-upsert": "true" if upsert else "false",
        }
        try:
            res = self._client.post(url, headers=headers, content=data)
        except httpx.HTTPError as exc:
            raise StorageServiceError("Unable to reach Supabase Storage") from exc
        if res.status_code in (409, 400) and not upsert and "already exists" in res.text.lower():
            raise FileExistsError("File already exists")
        if res.status_code not in (200, 201):
            raise StorageServiceError(
                f"Supabase Storage upload failed ({res.status_code})"
            )

    def _delete_keys(self, keys: list[str]) -> None:
        if not keys:
            return
        url = f"{self.base_url}/storage/v1/object/{self.bucket}"
        try:
            res = self._client.request(
                "DELETE",
                url,
                headers={**self._headers, "Content-Type": "application/json"},
                json={"prefixes": keys},
            )
        except httpx.HTTPError as exc:
            raise StorageServiceError("Unable to reach Supabase Storage") from exc
        if res.status_code not in (200, 204):
            raise StorageServiceError(
                f"Supabase Storage delete failed ({res.status_code})"
            )

    def get_stats(self, owner_id: str, workspace_id: str) -> tuple[int, int]:
        prefix = self._prefix(owner_id, workspace_id)
        objs = self._list_raw_objects(prefix)
        count = 0
        total = 0
        for obj in objs:
            if obj["_full_key"].endswith(f"/{_FOLDER_MARKER}"):
                continue
            count += 1
            meta = obj.get("metadata") or {}
            total += int(meta.get("size", 0))
        return count, total

    def import_files(
        self, owner_id: str, workspace_id: str, files: list[GeneratedFileItem]
    ) -> tuple[int, int]:
        if len(files) > MAX_WORKSPACE_FILES:
            raise ValueError(f"File count exceeds limit of {MAX_WORKSPACE_FILES}")
        total_bytes = sum(len(f.content.encode("utf-8")) for f in files)
        if total_bytes > MAX_WORKSPACE_TOTAL_BYTES:
            raise ValueError(
                f"Workspace size exceeds limit of {MAX_WORKSPACE_TOTAL_BYTES} bytes"
            )

        prefix = self._prefix(owner_id, workspace_id)
        if self._list_raw_objects(prefix):
            raise FileExistsError("Target workspace already exists")

        uploaded: list[str] = []
        try:
            for item in files:
                key = self._object_key(owner_id, workspace_id, item.path)
                self._upload_bytes(key, item.content.encode("utf-8"), upsert=False)
                uploaded.append(key)
        except Exception:
            if uploaded:
                self._delete_keys(uploaded)
            raise

        return len(files), total_bytes

    def list_entries(
        self, owner_id: str, workspace_id: str, search: str | None = None
    ) -> list[WorkspaceEntry]:
        prefix = self._prefix(owner_id, workspace_id)
        objs = self._list_raw_objects(prefix)
        term = search.strip().lower() if search and search.strip() else None
        entries: list[WorkspaceEntry] = []
        seen_folders: set[str] = set()

        for obj in objs:
            full_key = obj["_full_key"]
            rel = full_key[len(prefix) + 1 :]
            if not rel:
                continue

            parts = rel.split("/")
            for i in range(1, len(parts)):
                folder_rel = "/".join(parts[:i])
                if folder_rel not in seen_folders:
                    seen_folders.add(folder_rel)
                    if not term or term in parts[i - 1].lower() or term in folder_rel.lower():
                        entries.append(
                            WorkspaceEntry(
                                path=folder_rel,
                                name=parts[i - 1],
                                kind="folder",
                                size_bytes=0,
                                modified_at=datetime.now(timezone.utc),
                            )
                        )

            if parts[-1] == _FOLDER_MARKER:
                continue
            if term and term not in parts[-1].lower() and term not in rel.lower():
                continue

            meta = obj.get("metadata") or {}
            updated_raw = obj.get("updated_at") or obj.get("created_at")
            modified_at = (
                datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
                if isinstance(updated_raw, str)
                else datetime.now(timezone.utc)
            )
            entries.append(
                WorkspaceEntry(
                    path=rel,
                    name=parts[-1],
                    kind="file",
                    size_bytes=int(meta.get("size", 0)),
                    modified_at=modified_at,
                )
            )

        return sorted(entries, key=lambda e: e.path.lower())

    def read_file(
        self, owner_id: str, workspace_id: str, rel_path: str
    ) -> WorkspaceFileResponse:
        safe_rel = validate_safe_relative_path(rel_path)
        key = self._object_key(owner_id, workspace_id, safe_rel)
        raw = self._download_bytes(key)
        return WorkspaceFileResponse(
            path=safe_rel,
            content=raw.decode("utf-8"),
            size_bytes=len(raw),
            modified_at=datetime.now(timezone.utc),
        )

    def create_file(
        self, owner_id: str, workspace_id: str, rel_path: str, content: str
    ) -> WorkspaceFileResponse:
        safe_rel = validate_safe_relative_path(rel_path)
        new_bytes = content.encode("utf-8")
        if len(new_bytes) > MAX_WORKSPACE_FILE_BYTES:
            raise ValueError(f"File exceeds limit of {MAX_WORKSPACE_FILE_BYTES} bytes")

        count, total = self.get_stats(owner_id, workspace_id)
        if count + 1 > MAX_WORKSPACE_FILES:
            raise ValueError(f"Workspace file limit ({MAX_WORKSPACE_FILES}) reached")
        if total + len(new_bytes) > MAX_WORKSPACE_TOTAL_BYTES:
            raise ValueError(
                f"Workspace size limit ({MAX_WORKSPACE_TOTAL_BYTES} bytes) exceeded"
            )

        key = self._object_key(owner_id, workspace_id, safe_rel)
        self._upload_bytes(key, new_bytes, upsert=False)
        return WorkspaceFileResponse(
            path=safe_rel,
            content=content,
            size_bytes=len(new_bytes),
            modified_at=datetime.now(timezone.utc),
        )

    def write_file(
        self, owner_id: str, workspace_id: str, rel_path: str, content: str
    ) -> tuple[str, WorkspaceFileResponse]:
        safe_rel = validate_safe_relative_path(rel_path)
        key = self._object_key(owner_id, workspace_id, safe_rel)
        previous = self._download_bytes(key).decode("utf-8")

        new_bytes = content.encode("utf-8")
        if len(new_bytes) > MAX_WORKSPACE_FILE_BYTES:
            raise ValueError(f"File exceeds limit of {MAX_WORKSPACE_FILE_BYTES} bytes")

        _, total = self.get_stats(owner_id, workspace_id)
        if (total - len(previous.encode("utf-8")) + len(new_bytes)) > MAX_WORKSPACE_TOTAL_BYTES:
            raise ValueError(
                f"Workspace size limit ({MAX_WORKSPACE_TOTAL_BYTES} bytes) exceeded"
            )

        self._upload_bytes(key, new_bytes, upsert=True)
        return previous, WorkspaceFileResponse(
            path=safe_rel,
            content=content,
            size_bytes=len(new_bytes),
            modified_at=datetime.now(timezone.utc),
        )

    def create_folder(self, owner_id: str, workspace_id: str, rel_path: str) -> str:
        safe_rel = validate_safe_relative_path(rel_path)
        marker_key = self._object_key(owner_id, workspace_id, f"{safe_rel}/{_FOLDER_MARKER}")
        self._upload_bytes(marker_key, b"", upsert=True)
        return safe_rel

    def rename_entry(
        self, owner_id: str, workspace_id: str, old_path: str, new_path: str
    ) -> None:
        safe_old = validate_safe_relative_path(old_path)
        safe_new = validate_safe_relative_path(new_path)
        prefix = self._prefix(owner_id, workspace_id)
        objs = self._list_raw_objects(prefix)
        old_prefix = f"{prefix}/{safe_old}"
        matches = [
            o["_full_key"]
            for o in objs
            if o["_full_key"] == old_prefix or o["_full_key"].startswith(f"{old_prefix}/")
        ]
        if not matches:
            raise FileNotFoundError("Source path not found")

        for src_key in matches:
            suffix = src_key[len(old_prefix) :]
            dst_key = f"{prefix}/{safe_new}{suffix}"
            data = self._download_bytes(src_key)
            self._upload_bytes(dst_key, data, upsert=False)
        self._delete_keys(matches)

    def delete_entry(self, owner_id: str, workspace_id: str, rel_path: str) -> None:
        safe_rel = validate_safe_relative_path(rel_path)
        prefix = self._prefix(owner_id, workspace_id)
        objs = self._list_raw_objects(prefix)
        target_prefix = f"{prefix}/{safe_rel}"
        matches = [
            o["_full_key"]
            for o in objs
            if o["_full_key"] == target_prefix
            or o["_full_key"].startswith(f"{target_prefix}/")
        ]
        if not matches:
            raise FileNotFoundError("Path not found")
        self._delete_keys(matches)

    def delete_workspace_dir(self, owner_id: str, workspace_id: str) -> None:
        prefix = self._prefix(owner_id, workspace_id)
        objs = self._list_raw_objects(prefix)
        self._delete_keys([o["_full_key"] for o in objs])

    def export_zip(self, owner_id: str, workspace_id: str) -> bytes:
        prefix = self._prefix(owner_id, workspace_id)
        objs = self._list_raw_objects(prefix)
        if not objs:
            raise FileNotFoundError("Workspace not found")

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for obj in sorted(objs, key=lambda o: o["_full_key"]):
                full_key = obj["_full_key"]
                rel = full_key[len(prefix) + 1 :]
                if not rel or rel.endswith(_FOLDER_MARKER):
                    continue
                safe_arc = validate_safe_relative_path(rel)
                zf.writestr(safe_arc, self._download_bytes(full_key))
        return buffer.getvalue()
