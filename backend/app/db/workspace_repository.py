import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.schemas.workspace import FileVersionResponse, MAX_VERSIONS_PER_FILE


@dataclass(frozen=True)
class WorkspaceRecord:
    """Stored workspace metadata record."""

    id: str
    owner_id: str
    session_id: str
    name: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class FileVersionRecord:
    """Stored file version snapshot including content."""

    id: str
    workspace_id: str
    owner_id: str
    file_path: str
    content: str
    size_bytes: int
    created_at: datetime


class SQLiteWorkspaceRepository:
    """SQLite-backed workspace metadata and file version history store."""

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_workspaces_owner_id ON workspaces (owner_id)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS file_versions (
                    id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    content TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_file_versions_lookup ON file_versions (workspace_id, owner_id, file_path)"
            )

    @staticmethod
    def _row_to_workspace(row: sqlite3.Row) -> WorkspaceRecord:
        return WorkspaceRecord(
            id=row["id"],
            owner_id=row["owner_id"],
            session_id=row["session_id"],
            name=row["name"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def create_workspace(
        self, owner_id: str, session_id: str, name: str, workspace_id: str | None = None
    ) -> WorkspaceRecord:
        wid = workspace_id or str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (id, owner_id, session_id, name, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (wid, owner_id, session_id, name, now, now),
            )
            row = conn.execute(
                "SELECT * FROM workspaces WHERE id = ? AND owner_id = ?",
                (wid, owner_id),
            ).fetchone()
        assert row is not None
        return self._row_to_workspace(row)

    def list_workspaces(self, owner_id: str) -> list[WorkspaceRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workspaces WHERE owner_id = ? ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
        return [self._row_to_workspace(row) for row in rows]

    def get_workspace(self, workspace_id: str, owner_id: str) -> WorkspaceRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE id = ? AND owner_id = ?",
                (workspace_id, owner_id),
            ).fetchone()
        return self._row_to_workspace(row) if row else None

    def touch_workspace(self, workspace_id: str, owner_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE workspaces SET updated_at = ? WHERE id = ? AND owner_id = ?",
                (now, workspace_id, owner_id),
            )

    def delete_workspace(self, workspace_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM file_versions WHERE workspace_id = ? AND owner_id = ?",
                (workspace_id, owner_id),
            )
            cursor = conn.execute(
                "DELETE FROM workspaces WHERE id = ? AND owner_id = ?",
                (workspace_id, owner_id),
            )
        return cursor.rowcount > 0

    def add_version_snapshot(
        self, workspace_id: str, owner_id: str, file_path: str, content: str
    ) -> FileVersionResponse:
        version_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        size_bytes = len(content.encode("utf-8"))

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO file_versions (id, workspace_id, owner_id, file_path, content, size_bytes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (version_id, workspace_id, owner_id, file_path, content, size_bytes, now),
            )
            # Prune snapshots beyond MAX_VERSIONS_PER_FILE
            rows = conn.execute(
                """
                SELECT id FROM file_versions
                WHERE workspace_id = ? AND owner_id = ? AND file_path = ?
                ORDER BY created_at DESC
                """,
                (workspace_id, owner_id, file_path),
            ).fetchall()
            if len(rows) > MAX_VERSIONS_PER_FILE:
                stale_ids = [r["id"] for r in rows[MAX_VERSIONS_PER_FILE:]]
                placeholders = ",".join("?" for _ in stale_ids)
                conn.execute(
                    f"DELETE FROM file_versions WHERE id IN ({placeholders})",
                    stale_ids,
                )

        return FileVersionResponse(
            id=version_id,
            workspace_id=workspace_id,
            file_path=file_path,
            size_bytes=size_bytes,
            created_at=datetime.fromisoformat(now),
        )

    def list_versions(
        self, workspace_id: str, owner_id: str, file_path: str
    ) -> list[FileVersionResponse]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, workspace_id, file_path, size_bytes, created_at
                FROM file_versions
                WHERE workspace_id = ? AND owner_id = ? AND file_path = ?
                ORDER BY created_at DESC
                """,
                (workspace_id, owner_id, file_path),
            ).fetchall()
        return [
            FileVersionResponse(
                id=r["id"],
                workspace_id=r["workspace_id"],
                file_path=r["file_path"],
                size_bytes=r["size_bytes"],
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    def get_version(
        self, version_id: str, workspace_id: str, owner_id: str
    ) -> FileVersionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, workspace_id, owner_id, file_path, content, size_bytes, created_at
                FROM file_versions
                WHERE id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (version_id, workspace_id, owner_id),
            ).fetchone()
        if not row:
            return None
        return FileVersionRecord(
            id=row["id"],
            workspace_id=row["workspace_id"],
            owner_id=row["owner_id"],
            file_path=row["file_path"],
            content=row["content"],
            size_bytes=row["size_bytes"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
