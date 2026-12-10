import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol

from app.schemas.codegen import (
    CodeGenSessionResponse,
    GeneratedFileItem,
    validate_safe_relative_path,
    validate_session_limits,
)


class CodeGenRepository(Protocol):
    """Persistence abstraction for code generation sessions."""

    def init_db(self) -> None: ...

    def list_sessions(
        self, owner_id: str, plan_id: str | None = None
    ) -> list[CodeGenSessionResponse]: ...

    def get_session(
        self, session_id: str, owner_id: str
    ) -> CodeGenSessionResponse | None: ...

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
    ) -> CodeGenSessionResponse: ...

    def update_file(
        self,
        session_id: str,
        owner_id: str,
        file_path: str,
        content: str | None,
        new_path: str | None,
    ) -> CodeGenSessionResponse | None: ...

    def delete_file(
        self, session_id: str, owner_id: str, file_path: str
    ) -> CodeGenSessionResponse | None: ...

    def approve_session(
        self, session_id: str, owner_id: str
    ) -> CodeGenSessionResponse | None: ...

    def delete_session(self, session_id: str, owner_id: str) -> bool: ...


class SQLiteCodeGenRepository:
    """SQLite-backed code generation session store (isolated from workspace source)."""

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
                CREATE TABLE IF NOT EXISTS codegen_sessions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    target_scope TEXT NOT NULL,
                    tech_stack_json TEXT NOT NULL,
                    provider_mode TEXT NOT NULL,
                    provider_label TEXT NOT NULL,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    is_approved INTEGER NOT NULL DEFAULT 0,
                    files_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_codegen_owner_id ON codegen_sessions (owner_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_codegen_plan_id ON codegen_sessions (plan_id)"
            )

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> CodeGenSessionResponse:
        raw_files = json.loads(row["files_json"])
        files = [GeneratedFileItem.model_validate(item) for item in raw_files]
        return CodeGenSessionResponse(
            id=row["id"],
            owner_id=row["owner_id"],
            plan_id=row["plan_id"],
            target_scope=row["target_scope"],
            tech_stack=json.loads(row["tech_stack_json"]),
            provider_mode=row["provider_mode"],
            provider_label=row["provider_label"],
            is_demo=bool(row["is_demo"]),
            is_approved=bool(row["is_approved"]),
            files=files,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def list_sessions(
        self, owner_id: str, plan_id: str | None = None
    ) -> list[CodeGenSessionResponse]:
        query = "SELECT * FROM codegen_sessions WHERE owner_id = ?"
        params: list[str] = [owner_id]
        if plan_id:
            query += " AND plan_id = ?"
            params.append(plan_id)
        query += " ORDER BY updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_session(row) for row in rows]

    def get_session(
        self, session_id: str, owner_id: str
    ) -> CodeGenSessionResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM codegen_sessions WHERE id = ? AND owner_id = ?",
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
        now = datetime.now(timezone.utc).isoformat()
        session_id = str(uuid.uuid4())
        files_json = json.dumps([f.model_dump() for f in files])

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO codegen_sessions (
                    id, owner_id, plan_id, target_scope, tech_stack_json,
                    provider_mode, provider_label, is_demo, is_approved,
                    files_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    session_id,
                    owner_id,
                    plan_id,
                    target_scope,
                    json.dumps(tech_stack),
                    provider_mode,
                    provider_label,
                    1 if is_demo else 0,
                    files_json,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM codegen_sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            ).fetchone()

        assert row is not None
        return self._row_to_session(row)

    def _save_files(
        self,
        session_id: str,
        owner_id: str,
        files: list[GeneratedFileItem],
    ) -> CodeGenSessionResponse | None:
        validate_session_limits(files)
        updated_at = datetime.now(timezone.utc).isoformat()
        files_json = json.dumps([f.model_dump() for f in files])

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE codegen_sessions
                SET files_json = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (files_json, updated_at, session_id, owner_id),
            )
            row = conn.execute(
                "SELECT * FROM codegen_sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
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
        target_index = next(
            (i for i, f in enumerate(session.files) if f.path == normalized_old),
            None,
        )
        if target_index is None:
            raise LookupError("File not found in generation session")

        current_file = session.files[target_index]
        updated_path = new_path if new_path is not None else current_file.path
        updated_content = content if content is not None else current_file.content

        updated_files = list(session.files)
        updated_files[target_index] = GeneratedFileItem(
            path=updated_path,
            content=updated_content,
            language=current_file.language,
        )
        return self._save_files(session_id, owner_id, updated_files)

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

    def approve_session(
        self, session_id: str, owner_id: str
    ) -> CodeGenSessionResponse | None:
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE codegen_sessions
                SET is_approved = 1, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (updated_at, session_id, owner_id),
            )
            if cursor.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM codegen_sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            ).fetchone()
        return self._row_to_session(row) if row else None

    def delete_session(self, session_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM codegen_sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            )
        return cursor.rowcount > 0
