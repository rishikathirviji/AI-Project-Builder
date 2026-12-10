import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.db.migrate_sqlite_to_postgres import (
    TARGET_TABLES,
    inspect_sqlite_counts,
    run_migration,
    validate_postgres_schema,
)
from app.db.postgres_repositories import (
    PostgresCodeGenRepository,
    PostgresDebugRepository,
    PostgresPlanRepository,
    PostgresProjectRepository,
    PostgresWorkspaceRepository,
)
from app.db.repository import SQLiteProjectRepository
from app.schemas.codegen import GeneratedFileItem
from app.schemas.project import ProjectCreate, ProjectStatus
from app.services.supabase_storage import StorageServiceError, SupabaseWorkspaceStorage


class Phase9CloudAndMigrationTests(unittest.TestCase):
    """Tests for Phase 9 PostgreSQL repositories, Supabase Storage adapter, and migration."""

    def test_config_mode_switching(self) -> None:
        local_cfg = Settings(_env_file=None)
        self.assertEqual(local_cfg.database_mode, "sqlite")
        self.assertEqual(local_cfg.storage_mode, "local")

        cloud_cfg = Settings(
            _env_file=None,
            database_url="postgresql://user:pass@localhost:5432/postgres",
            supabase_url="https://demo.supabase.co",
            supabase_anon_key="anon",
            supabase_service_role_key="service-role",
            supabase_storage_bucket="workspaces",
        )
        self.assertEqual(cloud_cfg.database_mode, "postgresql")
        self.assertEqual(cloud_cfg.storage_mode, "supabase_storage")

    def test_dry_run_migration_reads_sqlite_without_modifying(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = str(Path(tmp) / "local.db")
            repo = SQLiteProjectRepository(db_file)
            repo.init_db()
            repo.create_project(
                owner_id="11111111-1111-1111-1111-111111111111",
                data=ProjectCreate(
                    name="Migrate Me",
                    description="Test migration record",
                    category="Web",
                    tech_stack=["Python"],
                    status=ProjectStatus.PLANNING,
                ),
            )

            counts = inspect_sqlite_counts(db_file)
            self.assertEqual(len(counts["projects"]), 1)

            summary = run_migration(sqlite_path=db_file, database_url="", dry_run=True)
            self.assertTrue(summary.dry_run)
            self.assertTrue(summary.schema_valid)
            proj_report = next(t for t in summary.tables if t.table == "projects")
            self.assertEqual(proj_report.source_count, 1)
            self.assertEqual(proj_report.migrated, 0)

            with self.assertRaises(ValueError):
                run_migration(sqlite_path=db_file, database_url="postgresql://x", dry_run=False, confirm=False)

    def test_migration_schema_validation_and_duplicate_prevention(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = str(Path(tmp) / "local.db")
            repo = SQLiteProjectRepository(db_file)
            repo.init_db()
            repo.create_project(
                owner_id="11111111-1111-1111-1111-111111111111",
                data=ProjectCreate(
                    name="Dup Check",
                    description="Idempotent migration test",
                    category="Web",
                    tech_stack=["FastAPI"],
                    status=ProjectStatus.PLANNING,
                ),
            )

            mock_conn = MagicMock()
            mock_conn.execute.return_value.fetchall.return_value = [("projects",)]
            missing = validate_postgres_schema(mock_conn)
            self.assertIn("workspaces", missing)
            self.assertEqual(len(missing), len(TARGET_TABLES) - 1)

            # Simulate full schema present & duplicate conflict (rowcount=0 on 2nd insert)
            mock_conn_full = MagicMock()
            mock_conn_full.__enter__.return_value = mock_conn_full
            mock_conn_full.execute.side_effect = [
                MagicMock(fetchall=MagicMock(return_value=[(t,) for t in TARGET_TABLES])),
                MagicMock(rowcount=0),  # ON CONFLICT DO NOTHING -> skipped_duplicates=1
            ]
            with patch("app.db.migrate_sqlite_to_postgres.psycopg.connect", return_value=mock_conn_full):
                res = run_migration(
                    sqlite_path=db_file,
                    database_url="postgresql://user:pass@localhost:5432/postgres",
                    dry_run=False,
                    confirm=True,
                )
            self.assertTrue(res.schema_valid)
            proj_rep = next(t for t in res.tables if t.table == "projects")
            self.assertEqual(proj_rep.skipped_duplicates, 1)
            self.assertEqual(proj_rep.migrated, 0)

    def test_postgres_repository_parameterized_queries(self) -> None:
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.execute.return_value.fetchall.return_value = []
        mock_pool = MagicMock()
        mock_pool.connection.return_value = mock_conn

        with patch("app.db.postgres_repositories.get_postgres_pool", return_value=mock_pool):
            p_repo = PostgresProjectRepository("postgresql://u:p@localhost/db")
            self.assertEqual(p_repo.list_projects("user-1"), [])
            sql_called, params = mock_conn.execute.call_args[0]
            self.assertIn("WHERE owner_id = %s", sql_called)
            self.assertEqual(params, ["user-1"])

            # Verify other Postgres repositories instantiate cleanly
            PostgresPlanRepository("postgresql://u:p@localhost/db").init_db()
            PostgresCodeGenRepository("postgresql://u:p@localhost/db").init_db()
            PostgresWorkspaceRepository("postgresql://u:p@localhost/db").init_db()
            PostgresDebugRepository("postgresql://u:p@localhost/db").init_db()

    def test_supabase_storage_path_security_limits_and_zip(self) -> None:
        storage = SupabaseWorkspaceStorage(
            supabase_url="https://demo.supabase.co",
            service_role_key="secret-service-key",
            bucket="workspaces",
        )

        # Path traversal rejected before any HTTP call
        with self.assertRaises(ValueError):
            storage.read_file("user-a", "ws-1", "../secret.txt")
        with self.assertRaises(ValueError):
            storage.create_file("user-a", "ws-1", ".env", "KEY=1")

        # Mocked upload, read, list, ZIP export, and failure handling
        stored: dict[str, bytes] = {}

        def fake_upload(key: str, data: bytes, upsert: bool) -> None:
            if key in stored and not upsert:
                raise FileExistsError("exists")
            stored[key] = data

        def fake_download(key: str) -> bytes:
            if key not in stored:
                raise FileNotFoundError("not found")
            return stored[key]

        def fake_list(prefix: str) -> list[dict]:
            return [
                {"_full_key": k, "metadata": {"size": len(v)}, "id": "1"}
                for k, v in stored.items()
                if k.startswith(f"{prefix}/")
            ]

        with (
            patch.object(storage, "_upload_bytes", side_effect=fake_upload),
            patch.object(storage, "_download_bytes", side_effect=fake_download),
            patch.object(storage, "_list_raw_objects", side_effect=fake_list),
        ):
            count, total = storage.import_files(
                "user-a",
                "ws-1",
                [GeneratedFileItem(path="src/app.py", content="print('hi')\n", language="python")],
            )
            self.assertEqual(count, 1)
            self.assertGreater(total, 0)

            # User B cannot see User A's files
            self.assertEqual(storage.list_entries("user-b", "ws-1"), [])
            with self.assertRaises(FileNotFoundError):
                storage.read_file("user-b", "ws-1", "src/app.py")

            # Update and ZIP export
            prev, updated = storage.write_file("user-a", "ws-1", "src/app.py", "print('v2')\n")
            self.assertEqual(prev, "print('hi')\n")
            self.assertEqual(updated.content, "print('v2')\n")

            zip_bytes = storage.export_zip("user-a", "ws-1")
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                self.assertEqual(zf.read("src/app.py").decode("utf-8"), "print('v2')\n")

        # Storage failure surfaces StorageServiceError without leaking key
        with patch.object(storage._client, "request", side_effect=RuntimeError("network")):
            with self.assertRaises(Exception) as ctx:
                storage._delete_keys(["user-a/ws-1/src/app.py"])
            self.assertNotIn("secret-service-key", str(ctx.exception))
        storage.close()


if __name__ == "__main__":
    unittest.main()
