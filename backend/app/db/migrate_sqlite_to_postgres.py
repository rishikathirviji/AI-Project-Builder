"""
Safe SQLite-to-PostgreSQL migration utility for AI Project Builder.

Defaults to --dry-run. Requires explicit --confirm to write to PostgreSQL.
Never deletes or modifies source SQLite data.
"""

import argparse
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg

from app.core.config import settings

TARGET_TABLES = (
    "projects",
    "project_plans",
    "codegen_sessions",
    "workspaces",
    "file_versions",
    "debug_scans",
    "debug_findings",
)


@dataclass
class TableMigrationReport:
    table: str
    source_count: int = 0
    migrated: int = 0
    skipped_duplicates: int = 0
    failed: list[str] = field(default_factory=list)


@dataclass
class MigrationSummary:
    dry_run: bool
    schema_valid: bool
    missing_tables: list[str] = field(default_factory=list)
    tables: list[TableMigrationReport] = field(default_factory=list)


def inspect_sqlite_counts(sqlite_path: str) -> dict[str, list[dict[str, Any]]]:
    """Read existing records from SQLite without modifying them."""
    path = Path(sqlite_path)
    if not path.exists():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")

    data: dict[str, list[dict[str, Any]]] = {}
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        existing_tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        for table in TARGET_TABLES:
            if table not in existing_tables:
                data[table] = []
                continue
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            data[table] = [dict(r) for r in rows]
    finally:
        conn.close()
    return data


def validate_postgres_schema(conn: psycopg.Connection[Any]) -> list[str]:
    """Return any required public tables missing in destination PostgreSQL."""
    rows = conn.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
        """
    ).fetchall()
    existing = {r[0] for r in rows}
    return [t for t in TARGET_TABLES if t not in existing]


def _insert_row(conn: psycopg.Connection[Any], table: str, row: dict[str, Any]) -> bool:
    """Insert a single row idempotently using ON CONFLICT (id) DO NOTHING."""
    if table == "projects":
        cur = conn.execute(
            """
            INSERT INTO public.projects (
                id, owner_id, name, description, category, tech_stack, status, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["owner_id"], row["name"], row["description"],
                row["category"], row["tech_stack"], row["status"],
                row["created_at"], row["updated_at"],
            ),
        )
    elif table == "project_plans":
        cur = conn.execute(
            """
            INSERT INTO public.project_plans (
                id, owner_id, project_id, idea, description, complexity,
                provider_mode, is_demo, plan_json, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["owner_id"], row["project_id"], row["idea"],
                row["description"], row["complexity"], row["provider_mode"],
                bool(row["is_demo"]), row["plan_json"], row["created_at"], row["updated_at"],
            ),
        )
    elif table == "codegen_sessions":
        cur = conn.execute(
            """
            INSERT INTO public.codegen_sessions (
                id, owner_id, plan_id, target_scope, tech_stack_json,
                provider_mode, provider_label, is_demo, is_approved,
                files_json, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s::jsonb, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["owner_id"], row["plan_id"], row["target_scope"],
                row["tech_stack_json"], row["provider_mode"], row["provider_label"],
                bool(row["is_demo"]), bool(row["is_approved"]),
                row["files_json"], row["created_at"], row["updated_at"],
            ),
        )
    elif table == "workspaces":
        cur = conn.execute(
            """
            INSERT INTO public.workspaces (
                id, owner_id, session_id, name, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["owner_id"], row["session_id"], row["name"],
                row["created_at"], row["updated_at"],
            ),
        )
    elif table == "file_versions":
        cur = conn.execute(
            """
            INSERT INTO public.file_versions (
                id, workspace_id, owner_id, file_path, content, size_bytes, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["workspace_id"], row["owner_id"], row["file_path"],
                row["content"], row["size_bytes"], row["created_at"],
            ),
        )
    elif table == "debug_scans":
        cur = conn.execute(
            """
            INSERT INTO public.debug_scans (
                id, owner_id, workspace_id, provider_mode, provider_label,
                is_demo, scanned_files_json, skipped_files_json, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["owner_id"], row["workspace_id"], row["provider_mode"],
                row["provider_label"], bool(row["is_demo"]),
                row["scanned_files_json"], row["skipped_files_json"], row["created_at"],
            ),
        )
    elif table == "debug_findings":
        cur = conn.execute(
            """
            INSERT INTO public.debug_findings (
                id, scan_id, owner_id, workspace_id, file_path,
                line_start, line_end, severity, source, title,
                explanation, suggested_correction, confidence, fix_status,
                original_code, proposed_code, diff_text, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row["id"], row["scan_id"], row["owner_id"], row["workspace_id"],
                row["file_path"], row["line_start"], row["line_end"], row["severity"],
                row["source"], row["title"], row["explanation"],
                row["suggested_correction"], row["confidence"], row["fix_status"],
                row["original_code"], row["proposed_code"], row["diff_text"],
                row["created_at"], row["updated_at"],
            ),
        )
    else:
        raise ValueError(f"Unsupported table: {table}")

    return cur.rowcount > 0


def run_migration(
    sqlite_path: str,
    database_url: str,
    dry_run: bool = True,
    confirm: bool = False,
) -> MigrationSummary:
    """Inspect SQLite data, validate PostgreSQL schema, and optionally migrate."""
    if not dry_run and not confirm:
        raise ValueError("Real migration requires explicit confirm=True (--confirm).")

    source_data = inspect_sqlite_counts(sqlite_path)
    summary = MigrationSummary(dry_run=dry_run, schema_valid=True)

    if dry_run and not database_url.strip():
        for table in TARGET_TABLES:
            summary.tables.append(
                TableMigrationReport(table=table, source_count=len(source_data[table]))
            )
        return summary

    with psycopg.connect(database_url, connect_timeout=10) as conn:
        missing = validate_postgres_schema(conn)
        if missing:
            summary.schema_valid = False
            summary.missing_tables = missing
            for table in TARGET_TABLES:
                summary.tables.append(
                    TableMigrationReport(table=table, source_count=len(source_data[table]))
                )
            return summary

        if dry_run:
            for table in TARGET_TABLES:
                summary.tables.append(
                    TableMigrationReport(table=table, source_count=len(source_data[table]))
                )
            return summary

        for table in TARGET_TABLES:
            rows = source_data[table]
            report = TableMigrationReport(table=table, source_count=len(rows))
            for row in rows:
                try:
                    with conn.transaction():
                        inserted = _insert_row(conn, table, row)
                    if inserted:
                        report.migrated += 1
                    else:
                        report.skipped_duplicates += 1
                except Exception as exc:
                    report.failed.append(f"id={row.get('id')}: {exc}")
            summary.tables.append(report)

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Safely migrate AI Project Builder records from SQLite to PostgreSQL."
    )
    parser.add_argument("--sqlite-path", default=settings.sqlite_db_path)
    parser.add_argument("--database-url", default=settings.database_url)
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Explicitly confirm writing records to PostgreSQL (otherwise runs in dry-run mode).",
    )
    args = parser.parse_args()

    dry_run = not args.confirm
    summary = run_migration(
        sqlite_path=args.sqlite_path,
        database_url=args.database_url,
        dry_run=dry_run,
        confirm=args.confirm,
    )

    print(f"Mode: {'DRY-RUN (no writes performed)' if summary.dry_run else 'LIVE MIGRATION'}")
    if not summary.schema_valid:
        print(f"Schema validation failed. Missing tables: {', '.join(summary.missing_tables)}")
        return 1

    for t in summary.tables:
        print(
            f"- {t.table}: source={t.source_count}, migrated={t.migrated}, "
            f"skipped_duplicates={t.skipped_duplicates}, failed={len(t.failed)}"
        )
        for err in t.failed:
            print(f"    ERROR: {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
