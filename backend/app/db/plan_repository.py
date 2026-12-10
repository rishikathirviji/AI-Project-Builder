import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol

from app.schemas.plan import (
    PlanSaveRequest,
    PlanSections,
    PlanUpdateRequest,
    ProjectComplexity,
    SavedPlanResponse,
)


class PlanRepository(Protocol):
    """Persistence abstraction for saved project plans."""

    def init_db(self) -> None: ...

    def list_plans(
        self, owner_id: str, project_id: str | None = None
    ) -> list[SavedPlanResponse]: ...

    def get_plan(self, plan_id: str, owner_id: str) -> SavedPlanResponse | None: ...

    def create_plan(self, owner_id: str, data: PlanSaveRequest) -> SavedPlanResponse: ...

    def update_plan(
        self, plan_id: str, owner_id: str, data: PlanUpdateRequest
    ) -> SavedPlanResponse | None: ...

    def delete_plan(self, plan_id: str, owner_id: str) -> bool: ...


class SQLitePlanRepository:
    """SQLite-backed plan repository for local development."""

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
                CREATE TABLE IF NOT EXISTS project_plans (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT,
                    idea TEXT NOT NULL,
                    description TEXT NOT NULL,
                    complexity TEXT NOT NULL,
                    provider_mode TEXT NOT NULL,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_project_plans_owner_id ON project_plans (owner_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_project_plans_project_id ON project_plans (project_id)"
            )

    @staticmethod
    def _row_to_plan(row: sqlite3.Row) -> SavedPlanResponse:
        complexity: ProjectComplexity = row["complexity"]
        return SavedPlanResponse(
            id=row["id"],
            owner_id=row["owner_id"],
            project_id=row["project_id"],
            idea=row["idea"],
            description=row["description"],
            complexity=complexity,
            provider_mode=row["provider_mode"],
            is_demo=bool(row["is_demo"]),
            plan=PlanSections.model_validate_json(row["plan_json"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def list_plans(
        self, owner_id: str, project_id: str | None = None
    ) -> list[SavedPlanResponse]:
        query = "SELECT * FROM project_plans WHERE owner_id = ?"
        params: list[str] = [owner_id]
        if project_id:
            query += " AND project_id = ?"
            params.append(project_id)
        query += " ORDER BY updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_plan(row) for row in rows]

    def get_plan(self, plan_id: str, owner_id: str) -> SavedPlanResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM project_plans WHERE id = ? AND owner_id = ?",
                (plan_id, owner_id),
            ).fetchone()
        return self._row_to_plan(row) if row else None

    def create_plan(self, owner_id: str, data: PlanSaveRequest) -> SavedPlanResponse:
        now = datetime.now(timezone.utc).isoformat()
        plan_id = str(uuid.uuid4())
        plan_json = json.dumps(data.plan.model_dump())

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO project_plans (
                    id, owner_id, project_id, idea, description, complexity,
                    provider_mode, is_demo, plan_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan_id,
                    owner_id,
                    data.project_id,
                    data.idea,
                    data.description,
                    data.complexity,
                    data.provider_mode,
                    1 if data.is_demo else 0,
                    plan_json,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM project_plans WHERE id = ? AND owner_id = ?",
                (plan_id, owner_id),
            ).fetchone()

        assert row is not None
        return self._row_to_plan(row)

    def update_plan(
        self, plan_id: str, owner_id: str, data: PlanUpdateRequest
    ) -> SavedPlanResponse | None:
        existing = self.get_plan(plan_id, owner_id)
        if existing is None:
            return None

        updates = data.model_dump(exclude_unset=True)
        idea = updates.get("idea", existing.idea)
        description = updates.get("description", existing.description)
        complexity = updates.get("complexity", existing.complexity)
        plan_obj = data.plan if data.plan is not None else existing.plan
        plan_json = json.dumps(plan_obj.model_dump())
        updated_at = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE project_plans
                SET idea = ?, description = ?, complexity = ?, plan_json = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (idea, description, complexity, plan_json, updated_at, plan_id, owner_id),
            )
            row = conn.execute(
                "SELECT * FROM project_plans WHERE id = ? AND owner_id = ?",
                (plan_id, owner_id),
            ).fetchone()

        return self._row_to_plan(row) if row else None

    def delete_plan(self, plan_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM project_plans WHERE id = ? AND owner_id = ?",
                (plan_id, owner_id),
            )
        return cursor.rowcount > 0
