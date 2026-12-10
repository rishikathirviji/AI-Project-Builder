import json
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.db.workspace_repository import FileVersionRecord, WorkspaceRecord
from app.schemas.codegen import (
    CodeGenSessionResponse,
    GeneratedFileItem,
    validate_safe_relative_path,
    validate_session_limits,
)
from app.schemas.debug import (
    AnalysisSource,
    ConfidenceLevel,
    DebugFindingResponse,
    DebugScanResponse,
    FixStatus,
    IssueSeverity,
)
from app.schemas.plan import (
    PlanSaveRequest,
    PlanSections,
    PlanUpdateRequest,
    ProjectComplexity,
    SavedPlanResponse,
)
from app.schemas.project import (
    ProjectCreate,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
)
from app.schemas.workspace import FileVersionResponse, MAX_VERSIONS_PER_FILE


_POOLS: dict[str, ConnectionPool] = {}
_POOL_LOCK = threading.Lock()


def get_postgres_pool(database_url: str) -> ConnectionPool:
    """Return a shared, thread-safe psycopg ConnectionPool for database_url."""
    with _POOL_LOCK:
        pool = _POOLS.get(database_url)
        if pool is None or pool.closed:
            pool = ConnectionPool(
                conninfo=database_url,
                min_size=1,
                max_size=5,
                timeout=10.0,
                max_idle=300.0,
                check=ConnectionPool.check_connection,
                kwargs={"row_factory": dict_row, "connect_timeout": 10},
                open=True,
            )
            _POOLS[database_url] = pool
        return pool


def close_postgres_pools() -> None:
    """Close all open PostgreSQL connection pools on application shutdown."""
    with _POOL_LOCK:
        for pool in _POOLS.values():
            if not pool.closed:
                pool.close()
        _POOLS.clear()


class _PostgresBase:
    """Shared transactional PostgreSQL connection helper using psycopg_pool."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection[dict[str, Any]]]:
        pool = get_postgres_pool(self.database_url)
        with pool.connection() as conn:
            with conn.transaction():
                yield conn

    def init_db(self) -> None:
        """Schema is managed via supabase_schema.sql in PostgreSQL."""
        return None


class PostgresProjectRepository(_PostgresBase):
    """PostgreSQL-backed project repository."""

    @staticmethod
    def _row_to_project(row: dict[str, Any]) -> ProjectResponse:
        tech_stack = row["tech_stack"]
        if isinstance(tech_stack, str):
            tech_stack = json.loads(tech_stack)
        return ProjectResponse(
            id=str(row["id"]),
            owner_id=str(row["owner_id"]),
            name=row["name"],
            description=row["description"],
            category=row["category"],
            tech_stack=tech_stack,
            status=ProjectStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_projects(
        self,
        owner_id: str,
        search: str | None = None,
        status: ProjectStatus | None = None,
    ) -> list[ProjectResponse]:
        query = "SELECT * FROM public.projects WHERE owner_id = %s"
        params: list[Any] = [owner_id]
        if status is not None:
            query += " AND status = %s"
            params.append(status.value)
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            query += (
                " AND (LOWER(name) LIKE %s OR LOWER(description) LIKE %s"
                " OR LOWER(category) LIKE %s OR LOWER(tech_stack::text) LIKE %s)"
            )
            params.extend([term, term, term, term])
        query += " ORDER BY updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_project(r) for r in rows]

    def get_project(self, project_id: str, owner_id: str) -> ProjectResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM public.projects WHERE id = %s AND owner_id = %s",
                (project_id, owner_id),
            ).fetchone()
        return self._row_to_project(row) if row else None

    def create_project(self, owner_id: str, data: ProjectCreate) -> ProjectResponse:
        now = datetime.now(timezone.utc)
        project_id = str(uuid.uuid4())
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO public.projects (
                    id, owner_id, name, description, category, tech_stack, status, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                RETURNING *
                """,
                (
                    project_id,
                    owner_id,
                    data.name,
                    data.description,
                    data.category,
                    json.dumps(data.tech_stack),
                    data.status.value,
                    now,
                    now,
                ),
            ).fetchone()
        assert row is not None
        return self._row_to_project(row)

    def update_project(
        self, project_id: str, owner_id: str, data: ProjectUpdate
    ) -> ProjectResponse | None:
        updates = data.model_dump(exclude_unset=True)
        now = datetime.now(timezone.utc)

        with self._connect() as conn:
            existing_row = conn.execute(
                "SELECT * FROM public.projects WHERE id = %s AND owner_id = %s",
                (project_id, owner_id),
            ).fetchone()
            if existing_row is None:
                return None

            existing = self._row_to_project(existing_row)
            name = updates.get("name", existing.name)
            description = updates.get("description", existing.description)
            category = updates.get("category", existing.category)
            tech_stack = updates.get("tech_stack", existing.tech_stack)
            status_val = updates.get("status", existing.status)
            status_str = status_val.value if isinstance(status_val, ProjectStatus) else str(status_val)

            row = conn.execute(
                """
                UPDATE public.projects
                SET name = %s, description = %s, category = %s, tech_stack = %s::jsonb, status = %s, updated_at = %s
                WHERE id = %s AND owner_id = %s
                RETURNING *
                """,
                (
                    name,
                    description,
                    category,
                    json.dumps(tech_stack),
                    status_str,
                    now,
                    project_id,
                    owner_id,
                ),
            ).fetchone()
        return self._row_to_project(row) if row else None

    def delete_project(self, project_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM public.projects WHERE id = %s AND owner_id = %s",
                (project_id, owner_id),
            )
        return cur.rowcount > 0


class PostgresPlanRepository(_PostgresBase):
    """PostgreSQL-backed saved project plan repository."""

    @staticmethod
    def _row_to_plan(row: dict[str, Any]) -> SavedPlanResponse:
        raw_plan = row["plan_json"]
        if isinstance(raw_plan, str):
            raw_plan = json.loads(raw_plan)
        complexity: ProjectComplexity = row["complexity"]
        return SavedPlanResponse(
            id=str(row["id"]),
            owner_id=str(row["owner_id"]),
            project_id=str(row["project_id"]) if row["project_id"] else None,
            idea=row["idea"],
            description=row["description"],
            complexity=complexity,
            provider_mode=row["provider_mode"],
            is_demo=bool(row["is_demo"]),
            plan=PlanSections.model_validate(raw_plan),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_plans(self, owner_id: str, project_id: str | None = None) -> list[SavedPlanResponse]:
        query = "SELECT * FROM public.project_plans WHERE owner_id = %s"
        params: list[Any] = [owner_id]
        if project_id:
            query += " AND project_id = %s"
            params.append(project_id)
        query += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_plan(r) for r in rows]

    def get_plan(self, plan_id: str, owner_id: str) -> SavedPlanResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM public.project_plans WHERE id = %s AND owner_id = %s",
                (plan_id, owner_id),
            ).fetchone()
        return self._row_to_plan(row) if row else None

    def create_plan(self, owner_id: str, data: PlanSaveRequest) -> SavedPlanResponse:
        now = datetime.now(timezone.utc)
        plan_id = str(uuid.uuid4())
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO public.project_plans (
                    id, owner_id, project_id, idea, description, complexity,
                    provider_mode, is_demo, plan_json, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                RETURNING *
                """,
                (
                    plan_id,
                    owner_id,
                    data.project_id,
                    data.idea,
                    data.description,
                    data.complexity,
                    data.provider_mode,
                    data.is_demo,
                    json.dumps(data.plan.model_dump()),
                    now,
                    now,
                ),
            ).fetchone()
        assert row is not None
        return self._row_to_plan(row)

    def update_plan(
        self, plan_id: str, owner_id: str, data: PlanUpdateRequest
    ) -> SavedPlanResponse | None:
        updates = data.model_dump(exclude_unset=True)
        now = datetime.now(timezone.utc)

        with self._connect() as conn:
            existing_row = conn.execute(
                "SELECT * FROM public.project_plans WHERE id = %s AND owner_id = %s",
                (plan_id, owner_id),
            ).fetchone()
            if existing_row is None:
                return None

            existing = self._row_to_plan(existing_row)
            idea = updates.get("idea", existing.idea)
            description = updates.get("description", existing.description)
            complexity = updates.get("complexity", existing.complexity)
            plan_obj = data.plan if data.plan is not None else existing.plan

            row = conn.execute(
                """
                UPDATE public.project_plans
                SET idea = %s, description = %s, complexity = %s, plan_json = %s::jsonb, updated_at = %s
                WHERE id = %s AND owner_id = %s
                RETURNING *
                """,
                (
                    idea,
                    description,
                    complexity,
                    json.dumps(plan_obj.model_dump()),
                    now,
                    plan_id,
                    owner_id,
                ),
            ).fetchone()
        return self._row_to_plan(row) if row else None

    def delete_plan(self, plan_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM public.project_plans WHERE id = %s AND owner_id = %s",
                (plan_id, owner_id),
            )
        return cur.rowcount > 0


class PostgresCodeGenRepository(_PostgresBase):
    """PostgreSQL-backed code generation session repository."""

    @staticmethod
    def _row_to_session(row: dict[str, Any]) -> CodeGenSessionResponse:
        raw_files = row["files_json"]
        if isinstance(raw_files, str):
            raw_files = json.loads(raw_files)
        raw_stack = row["tech_stack_json"]
        if isinstance(raw_stack, str):
            raw_stack = json.loads(raw_stack)
        return CodeGenSessionResponse(
            id=str(row["id"]),
            owner_id=str(row["owner_id"]),
            plan_id=str(row["plan_id"]),
            target_scope=row["target_scope"],
            tech_stack=raw_stack,
            provider_mode=row["provider_mode"],
            provider_label=row["provider_label"],
            is_demo=bool(row["is_demo"]),
            is_approved=bool(row["is_approved"]),
            files=[GeneratedFileItem.model_validate(f) for f in raw_files],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_sessions(
        self, owner_id: str, plan_id: str | None = None
    ) -> list[CodeGenSessionResponse]:
        query = "SELECT * FROM public.codegen_sessions WHERE owner_id = %s"
        params: list[Any] = [owner_id]
        if plan_id:
            query += " AND plan_id = %s"
            params.append(plan_id)
        query += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_session(r) for r in rows]

    def get_session(self, session_id: str, owner_id: str) -> CodeGenSessionResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM public.codegen_sessions WHERE id = %s AND owner_id = %s",
                (session_id, owner_id),
            ).fetchone()
        return self._row_to_session(row) if row else None

    def create_session(
        self,
        owner_id: str,
        plan_id: str,
        target_scope: str,
        tech_stack: list[str],
        provider_mode: str,
        provider_label: str,
        is_demo: bool,
        files: list[GeneratedFileItem],
    ) -> CodeGenSessionResponse:
        validate_session_limits(files)
        now = datetime.now(timezone.utc)
        session_id = str(uuid.uuid4())
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO public.codegen_sessions (
                    id, owner_id, plan_id, target_scope, tech_stack_json,
                    provider_mode, provider_label, is_demo, is_approved,
                    files_json, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, %s, FALSE, %s::jsonb, %s, %s)
                RETURNING *
                """,
                (
                    session_id,
                    owner_id,
                    plan_id,
                    target_scope,
                    json.dumps(tech_stack),
                    provider_mode,
                    provider_label,
                    is_demo,
                    json.dumps([f.model_dump() for f in files]),
                    now,
                    now,
                ),
            ).fetchone()
        assert row is not None
        return self._row_to_session(row)

    def _save_files(
        self, session_id: str, owner_id: str, files: list[GeneratedFileItem]
    ) -> CodeGenSessionResponse | None:
        validate_session_limits(files)
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE public.codegen_sessions
                SET files_json = %s::jsonb, updated_at = %s
                WHERE id = %s AND owner_id = %s
                RETURNING *
                """,
                (json.dumps([f.model_dump() for f in files]), now, session_id, owner_id),
            ).fetchone()
        return self._row_to_session(row) if row else None

    def update_file(
        self,
        session_id: str,
        owner_id: str,
        file_path: str,
        content: str | None,
        new_path: str | None,
    ) -> CodeGenSessionResponse | None:
        session = self.get_session(session_id, owner_id)
        if session is None:
            return None
        normalized_old = validate_safe_relative_path(file_path)
        idx = next((i for i, f in enumerate(session.files) if f.path == normalized_old), None)
        if idx is None:
            raise LookupError("File not found in generation session")
        cur = session.files[idx]
        updated = list(session.files)
        updated[idx] = GeneratedFileItem(
            path=new_path if new_path is not None else cur.path,
            content=content if content is not None else cur.content,
            language=cur.language,
        )
        return self._save_files(session_id, owner_id, updated)

    def delete_file(
        self, session_id: str, owner_id: str, file_path: str
    ) -> CodeGenSessionResponse | None:
        session = self.get_session(session_id, owner_id)
        if session is None:
            return None
        normalized = validate_safe_relative_path(file_path)
        remaining = [f for f in session.files if f.path != normalized]
        if len(remaining) == len(session.files):
            raise LookupError("File not found in generation session")
        if not remaining:
            raise ValueError("Cannot delete the last remaining file in a session")
        return self._save_files(session_id, owner_id, remaining)

    def approve_session(self, session_id: str, owner_id: str) -> CodeGenSessionResponse | None:
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE public.codegen_sessions
                SET is_approved = TRUE, updated_at = %s
                WHERE id = %s AND owner_id = %s
                RETURNING *
                """,
                (now, session_id, owner_id),
            ).fetchone()
        return self._row_to_session(row) if row else None

    def delete_session(self, session_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM public.codegen_sessions WHERE id = %s AND owner_id = %s",
                (session_id, owner_id),
            )
        return cur.rowcount > 0


class PostgresWorkspaceRepository(_PostgresBase):
    """PostgreSQL-backed workspace metadata and file version history store."""

    @staticmethod
    def _row_to_workspace(row: dict[str, Any]) -> WorkspaceRecord:
        return WorkspaceRecord(
            id=str(row["id"]),
            owner_id=str(row["owner_id"]),
            session_id=str(row["session_id"]),
            name=row["name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def create_workspace(
        self, owner_id: str, session_id: str, name: str, workspace_id: str | None = None
    ) -> WorkspaceRecord:
        wid = workspace_id or str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO public.workspaces (id, owner_id, session_id, name, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (wid, owner_id, session_id, name, now, now),
            ).fetchone()
        assert row is not None
        return self._row_to_workspace(row)

    def list_workspaces(self, owner_id: str) -> list[WorkspaceRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM public.workspaces WHERE owner_id = %s ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
        return [self._row_to_workspace(r) for r in rows]

    def get_workspace(self, workspace_id: str, owner_id: str) -> WorkspaceRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM public.workspaces WHERE id = %s AND owner_id = %s",
                (workspace_id, owner_id),
            ).fetchone()
        return self._row_to_workspace(row) if row else None

    def touch_workspace(self, workspace_id: str, owner_id: str) -> None:
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            conn.execute(
                "UPDATE public.workspaces SET updated_at = %s WHERE id = %s AND owner_id = %s",
                (now, workspace_id, owner_id),
            )

    def delete_workspace(self, workspace_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM public.file_versions WHERE workspace_id = %s AND owner_id = %s",
                (workspace_id, owner_id),
            )
            cur = conn.execute(
                "DELETE FROM public.workspaces WHERE id = %s AND owner_id = %s",
                (workspace_id, owner_id),
            )
        return cur.rowcount > 0

    def add_version_snapshot(
        self, workspace_id: str, owner_id: str, file_path: str, content: str
    ) -> FileVersionResponse:
        version_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        size_bytes = len(content.encode("utf-8"))

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO public.file_versions (id, workspace_id, owner_id, file_path, content, size_bytes, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (version_id, workspace_id, owner_id, file_path, content, size_bytes, now),
            )
            rows = conn.execute(
                """
                SELECT id FROM public.file_versions
                WHERE workspace_id = %s AND owner_id = %s AND file_path = %s
                ORDER BY created_at DESC
                """,
                (workspace_id, owner_id, file_path),
            ).fetchall()
            if len(rows) > MAX_VERSIONS_PER_FILE:
                stale_ids = [r["id"] for r in rows[MAX_VERSIONS_PER_FILE:]]
                conn.execute(
                    "DELETE FROM public.file_versions WHERE id = ANY(%s)",
                    (stale_ids,),
                )

        return FileVersionResponse(
            id=version_id,
            workspace_id=workspace_id,
            file_path=file_path,
            size_bytes=size_bytes,
            created_at=now,
        )

    def list_versions(
        self, workspace_id: str, owner_id: str, file_path: str
    ) -> list[FileVersionResponse]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, workspace_id, file_path, size_bytes, created_at
                FROM public.file_versions
                WHERE workspace_id = %s AND owner_id = %s AND file_path = %s
                ORDER BY created_at DESC
                """,
                (workspace_id, owner_id, file_path),
            ).fetchall()
        return [
            FileVersionResponse(
                id=str(r["id"]),
                workspace_id=str(r["workspace_id"]),
                file_path=r["file_path"],
                size_bytes=r["size_bytes"],
                created_at=r["created_at"],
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
                FROM public.file_versions
                WHERE id = %s AND workspace_id = %s AND owner_id = %s
                """,
                (version_id, workspace_id, owner_id),
            ).fetchone()
        if not row:
            return None
        return FileVersionRecord(
            id=str(row["id"]),
            workspace_id=str(row["workspace_id"]),
            owner_id=str(row["owner_id"]),
            file_path=row["file_path"],
            content=row["content"],
            size_bytes=row["size_bytes"],
            created_at=row["created_at"],
        )


class PostgresDebugRepository(_PostgresBase):
    """PostgreSQL-backed debugging scans and findings repository."""

    @staticmethod
    def _row_to_finding(row: dict[str, Any]) -> DebugFindingResponse:
        sev: IssueSeverity = row["severity"]
        src: AnalysisSource = row["source"]
        conf: ConfidenceLevel = row["confidence"]
        status: FixStatus = row["fix_status"]
        return DebugFindingResponse(
            id=str(row["id"]),
            scan_id=str(row["scan_id"]),
            workspace_id=str(row["workspace_id"]),
            file_path=row["file_path"],
            line_start=row["line_start"],
            line_end=row["line_end"],
            severity=sev,
            source=src,
            title=row["title"],
            explanation=row["explanation"],
            suggested_correction=row["suggested_correction"],
            confidence=conf,
            fix_status=status,
            original_code=row["original_code"],
            proposed_code=row["proposed_code"],
            diff_text=row["diff_text"],
        )

    def create_scan(
        self,
        owner_id: str,
        workspace_id: str,
        provider_mode: str,
        provider_label: str,
        is_demo: bool,
        scanned_files: list[str],
        skipped_files: list[str],
        findings: list[dict[str, Any]],
    ) -> DebugScanResponse:
        scan_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO public.debug_scans (
                    id, owner_id, workspace_id, provider_mode, provider_label,
                    is_demo, scanned_files_json, skipped_files_json, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                """,
                (
                    scan_id,
                    owner_id,
                    workspace_id,
                    provider_mode,
                    provider_label,
                    is_demo,
                    json.dumps(scanned_files),
                    json.dumps(skipped_files),
                    now,
                ),
            )
            for item in findings:
                conn.execute(
                    """
                    INSERT INTO public.debug_findings (
                        id, scan_id, owner_id, workspace_id, file_path,
                        line_start, line_end, severity, source, title,
                        explanation, suggested_correction, confidence,
                        fix_status, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s)
                    """,
                    (
                        str(uuid.uuid4()),
                        scan_id,
                        owner_id,
                        workspace_id,
                        item["file_path"],
                        item.get("line_start"),
                        item.get("line_end"),
                        item["severity"],
                        item["source"],
                        item["title"],
                        item["explanation"],
                        item["suggested_correction"],
                        item["confidence"],
                        now,
                        now,
                    ),
                )

        result = self.get_scan(scan_id=scan_id, owner_id=owner_id)
        assert result is not None
        return result

    def list_scans(
        self, owner_id: str, workspace_id: str | None = None
    ) -> list[DebugScanResponse]:
        query = "SELECT * FROM public.debug_scans WHERE owner_id = %s"
        params: list[Any] = [owner_id]
        if workspace_id:
            query += " AND workspace_id = %s"
            params.append(workspace_id)
        query += " ORDER BY created_at DESC"

        with self._connect() as conn:
            scans = conn.execute(query, params).fetchall()
            results: list[DebugScanResponse] = []
            for s in scans:
                f_rows = conn.execute(
                    "SELECT * FROM public.debug_findings WHERE scan_id = %s AND owner_id = %s ORDER BY created_at ASC",
                    (s["id"], owner_id),
                ).fetchall()
                scanned = s["scanned_files_json"]
                skipped = s["skipped_files_json"]
                results.append(
                    DebugScanResponse(
                        id=str(s["id"]),
                        owner_id=str(s["owner_id"]),
                        workspace_id=str(s["workspace_id"]),
                        provider_mode=s["provider_mode"],
                        provider_label=s["provider_label"],
                        is_demo=bool(s["is_demo"]),
                        scanned_files=json.loads(scanned) if isinstance(scanned, str) else scanned,
                        skipped_files=json.loads(skipped) if isinstance(skipped, str) else skipped,
                        findings=[self._row_to_finding(r) for r in f_rows],
                        created_at=s["created_at"],
                    )
                )
        return results

    def get_scan(self, scan_id: str, owner_id: str) -> DebugScanResponse | None:
        with self._connect() as conn:
            s = conn.execute(
                "SELECT * FROM public.debug_scans WHERE id = %s AND owner_id = %s",
                (scan_id, owner_id),
            ).fetchone()
            if not s:
                return None
            f_rows = conn.execute(
                "SELECT * FROM public.debug_findings WHERE scan_id = %s AND owner_id = %s ORDER BY created_at ASC",
                (scan_id, owner_id),
            ).fetchall()
        scanned = s["scanned_files_json"]
        skipped = s["skipped_files_json"]
        return DebugScanResponse(
            id=str(s["id"]),
            owner_id=str(s["owner_id"]),
            workspace_id=str(s["workspace_id"]),
            provider_mode=s["provider_mode"],
            provider_label=s["provider_label"],
            is_demo=bool(s["is_demo"]),
            scanned_files=json.loads(scanned) if isinstance(scanned, str) else scanned,
            skipped_files=json.loads(skipped) if isinstance(skipped, str) else skipped,
            findings=[self._row_to_finding(r) for r in f_rows],
            created_at=s["created_at"],
        )

    def get_finding(self, finding_id: str, owner_id: str) -> DebugFindingResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM public.debug_findings WHERE id = %s AND owner_id = %s",
                (finding_id, owner_id),
            ).fetchone()
        return self._row_to_finding(row) if row else None

    def save_fix_preview(
        self,
        finding_id: str,
        owner_id: str,
        original_code: str,
        proposed_code: str,
        diff_text: str,
    ) -> DebugFindingResponse | None:
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE public.debug_findings
                SET original_code = %s, proposed_code = %s, diff_text = %s,
                    fix_status = 'pending', updated_at = %s
                WHERE id = %s AND owner_id = %s
                RETURNING *
                """,
                (original_code, proposed_code, diff_text, now, finding_id, owner_id),
            ).fetchone()
        return self._row_to_finding(row) if row else None

    def update_fix_status(
        self, finding_id: str, owner_id: str, status: FixStatus
    ) -> DebugFindingResponse | None:
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE public.debug_findings
                SET fix_status = %s, updated_at = %s
                WHERE id = %s AND owner_id = %s
                RETURNING *
                """,
                (status, now, finding_id, owner_id),
            ).fetchone()
        return self._row_to_finding(row) if row else None
