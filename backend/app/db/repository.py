import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol

from app.schemas.project import (
    ProjectCreate,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
)


class ProjectRepository(Protocol):
    """Persistence abstraction for projects (SQLite dev / Supabase Postgres ready)."""

    def init_db(self) -> None: ...

    def list_projects(
        self,
        owner_id: str,
        search: str | None = None,
        status: ProjectStatus | None = None,
    ) -> list[ProjectResponse]: ...

    def get_project(self, project_id: str, owner_id: str) -> ProjectResponse | None: ...

    def create_project(self, owner_id: str, data: ProjectCreate) -> ProjectResponse: ...

    def update_project(
        self, project_id: str, owner_id: str, data: ProjectUpdate
    ) -> ProjectResponse | None: ...

    def delete_project(self, project_id: str, owner_id: str) -> bool: ...


class SQLiteProjectRepository:
    """SQLite-backed project repository for local development."""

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
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    tech_stack TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_owner_id ON projects (owner_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_status ON projects (status)"
            )

    @staticmethod
    def _row_to_project(row: sqlite3.Row) -> ProjectResponse:
        return ProjectResponse(
            id=row["id"],
            owner_id=row["owner_id"],
            name=row["name"],
            description=row["description"],
            category=row["category"],
            tech_stack=json.loads(row["tech_stack"]),
            status=ProjectStatus(row["status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def list_projects(
        self,
        owner_id: str,
        search: str | None = None,
        status: ProjectStatus | None = None,
    ) -> list[ProjectResponse]:
        query = "SELECT * FROM projects WHERE owner_id = ?"
        params: list[str] = [owner_id]

        if status is not None:
            query += " AND status = ?"
            params.append(status.value)

        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            query += (
                " AND (LOWER(name) LIKE ? OR LOWER(description) LIKE ?"
                " OR LOWER(category) LIKE ? OR LOWER(tech_stack) LIKE ?)"
            )
            params.extend([term, term, term, term])

        query += " ORDER BY updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_project(row) for row in rows]

    def get_project(self, project_id: str, owner_id: str) -> ProjectResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()
        return self._row_to_project(row) if row else None

    def create_project(self, owner_id: str, data: ProjectCreate) -> ProjectResponse:
        now = datetime.now(timezone.utc).isoformat()
        project_id = str(uuid.uuid4())
        tech_stack_json = json.dumps(data.tech_stack)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    id, owner_id, name, description, category, tech_stack, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    owner_id,
                    data.name,
                    data.description,
                    data.category,
                    tech_stack_json,
                    data.status.value,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()

        assert row is not None
        return self._row_to_project(row)

    def update_project(
        self, project_id: str, owner_id: str, data: ProjectUpdate
    ) -> ProjectResponse | None:
        existing = self.get_project(project_id, owner_id)
        if existing is None:
            return None

        updates = data.model_dump(exclude_unset=True)
        name = updates.get("name", existing.name)
        description = updates.get("description", existing.description)
        category = updates.get("category", existing.category)
        tech_stack = updates.get("tech_stack", existing.tech_stack)
        status_val = updates.get("status", existing.status)
        status_str = (
            status_val.value if isinstance(status_val, ProjectStatus) else str(status_val)
        )
        updated_at = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE projects
                SET name = ?, description = ?, category = ?, tech_stack = ?, status = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    name,
                    description,
                    category,
                    json.dumps(tech_stack),
                    status_str,
                    updated_at,
                    project_id,
                    owner_id,
                ),
            )
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()

        return self._row_to_project(row) if row else None

    def delete_project(self, project_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM projects WHERE id = ? AND owner_id = ?",
                (project_id, owner_id),
            )
        return cursor.rowcount > 0
