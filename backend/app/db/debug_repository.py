import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.schemas.debug import (
    AnalysisSource,
    ConfidenceLevel,
    DebugFindingResponse,
    DebugScanResponse,
    FixStatus,
    IssueSeverity,
)


class SQLiteDebugRepository:
    """SQLite-backed store for debugging scans, findings, and fix proposals."""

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
                CREATE TABLE IF NOT EXISTS debug_scans (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    provider_mode TEXT NOT NULL,
                    provider_label TEXT NOT NULL,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    scanned_files_json TEXT NOT NULL,
                    skipped_files_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_debug_scans_owner ON debug_scans (owner_id, workspace_id)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS debug_findings (
                    id TEXT PRIMARY KEY,
                    scan_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    line_start INTEGER,
                    line_end INTEGER,
                    severity TEXT NOT NULL,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    explanation TEXT NOT NULL,
                    suggested_correction TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    fix_status TEXT NOT NULL DEFAULT 'pending',
                    original_code TEXT,
                    proposed_code TEXT,
                    diff_text TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_debug_findings_scan ON debug_findings (scan_id, owner_id)"
            )

    @staticmethod
    def _row_to_finding(row: sqlite3.Row) -> DebugFindingResponse:
        sev: IssueSeverity = row["severity"]
        src: AnalysisSource = row["source"]
        conf: ConfidenceLevel = row["confidence"]
        status: FixStatus = row["fix_status"]
        return DebugFindingResponse(
            id=row["id"],
            scan_id=row["scan_id"],
            workspace_id=row["workspace_id"],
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
        findings: list[dict],
    ) -> DebugScanResponse:
        scan_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO debug_scans (
                    id, owner_id, workspace_id, provider_mode, provider_label,
                    is_demo, scanned_files_json, skipped_files_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scan_id,
                    owner_id,
                    workspace_id,
                    provider_mode,
                    provider_label,
                    1 if is_demo else 0,
                    json.dumps(scanned_files),
                    json.dumps(skipped_files),
                    now,
                ),
            )
            for item in findings:
                finding_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO debug_findings (
                        id, scan_id, owner_id, workspace_id, file_path,
                        line_start, line_end, severity, source, title,
                        explanation, suggested_correction, confidence,
                        fix_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                    """,
                    (
                        finding_id,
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
        query = "SELECT * FROM debug_scans WHERE owner_id = ?"
        params: list[str] = [owner_id]
        if workspace_id:
            query += " AND workspace_id = ?"
            params.append(workspace_id)
        query += " ORDER BY created_at DESC"

        with self._connect() as conn:
            scan_rows = conn.execute(query, params).fetchall()
            results: list[DebugScanResponse] = []
            for s in scan_rows:
                f_rows = conn.execute(
                    "SELECT * FROM debug_findings WHERE scan_id = ? AND owner_id = ? ORDER BY created_at ASC",
                    (s["id"], owner_id),
                ).fetchall()
                results.append(
                    DebugScanResponse(
                        id=s["id"],
                        owner_id=s["owner_id"],
                        workspace_id=s["workspace_id"],
                        provider_mode=s["provider_mode"],
                        provider_label=s["provider_label"],
                        is_demo=bool(s["is_demo"]),
                        scanned_files=json.loads(s["scanned_files_json"]),
                        skipped_files=json.loads(s["skipped_files_json"]),
                        findings=[self._row_to_finding(r) for r in f_rows],
                        created_at=datetime.fromisoformat(s["created_at"]),
                    )
                )
        return results

    def get_scan(self, scan_id: str, owner_id: str) -> DebugScanResponse | None:
        with self._connect() as conn:
            s = conn.execute(
                "SELECT * FROM debug_scans WHERE id = ? AND owner_id = ?",
                (scan_id, owner_id),
            ).fetchone()
            if not s:
                return None
            f_rows = conn.execute(
                "SELECT * FROM debug_findings WHERE scan_id = ? AND owner_id = ? ORDER BY created_at ASC",
                (scan_id, owner_id),
            ).fetchall()

        return DebugScanResponse(
            id=s["id"],
            owner_id=s["owner_id"],
            workspace_id=s["workspace_id"],
            provider_mode=s["provider_mode"],
            provider_label=s["provider_label"],
            is_demo=bool(s["is_demo"]),
            scanned_files=json.loads(s["scanned_files_json"]),
            skipped_files=json.loads(s["skipped_files_json"]),
            findings=[self._row_to_finding(r) for r in f_rows],
            created_at=datetime.fromisoformat(s["created_at"]),
        )

    def get_finding(
        self, finding_id: str, owner_id: str
    ) -> DebugFindingResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM debug_findings WHERE id = ? AND owner_id = ?",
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
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE debug_findings
                SET original_code = ?, proposed_code = ?, diff_text = ?,
                    fix_status = 'pending', updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (original_code, proposed_code, diff_text, now, finding_id, owner_id),
            )
            if cursor.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM debug_findings WHERE id = ? AND owner_id = ?",
                (finding_id, owner_id),
            ).fetchone()
        return self._row_to_finding(row) if row else None

    def update_fix_status(
        self, finding_id: str, owner_id: str, status: FixStatus
    ) -> DebugFindingResponse | None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE debug_findings
                SET fix_status = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (status, now, finding_id, owner_id),
            )
            if cursor.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM debug_findings WHERE id = ? AND owner_id = ?",
                (finding_id, owner_id),
            ).fetchone()
        return self._row_to_finding(row) if row else None
