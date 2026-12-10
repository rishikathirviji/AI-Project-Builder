import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.core.dependencies import (
    get_codegen_repository,
    get_debug_repository,
    get_plan_repository,
    get_project_repository,
    get_user_repository,
    get_workspace_repository,
    get_workspace_storage,
)
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.codegen_repository import SQLiteCodeGenRepository
from app.db.debug_repository import SQLiteDebugRepository
from app.db.plan_repository import SQLitePlanRepository
from app.db.repository import SQLiteProjectRepository
from app.db.user_repository import SQLiteUserRepository
from app.db.workspace_repository import SQLiteWorkspaceRepository
from app.main import create_app
from app.schemas.codegen import (
    GeneratedFileItem,
    MAX_FILES_PER_SESSION,
    MAX_FILE_BYTES,
    validate_safe_relative_path,
    validate_session_limits,
)
from app.schemas.workspace import MAX_WORKSPACE_FILES, MAX_WORKSPACE_FILE_BYTES
from app.services.ai_codegen import get_ai_codegen_provider
from app.services.ai_debugger import redact_secrets
from app.services.ai_planner import AIProviderError, get_ai_planner_provider
from app.services.workspace_storage import LocalWorkspaceStorage


class AIProjectBuilderE2ETests(unittest.TestCase):
    """End-to-end regression and production-readiness tests for Phases 1-8."""

    def setUp(self) -> None:
        self._orig_settings = {
            "supabase_url": settings.supabase_url,
            "supabase_anon_key": settings.supabase_anon_key,
            "supabase_jwt_secret": settings.supabase_jwt_secret,
            "supabase_service_role_key": settings.supabase_service_role_key,
            "database_url": settings.database_url,
        }
        settings.supabase_url = ""
        settings.supabase_anon_key = ""
        settings.supabase_jwt_secret = ""
        settings.supabase_service_role_key = ""
        settings.database_url = ""

        self._tmp = tempfile.TemporaryDirectory()
        self.db_file = str(Path(self._tmp.name) / "test.db")
        self.ws_dir = str(Path(self._tmp.name) / "workspaces")
        self.client = self._build_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()
        for k, v in self._orig_settings.items():
            setattr(settings, k, v)

    def _build_client(self) -> TestClient:
        proj_repo = SQLiteProjectRepository(self.db_file)
        proj_repo.init_db()
        user_repo = SQLiteUserRepository(self.db_file)
        user_repo.init_db()
        plan_repo = SQLitePlanRepository(self.db_file)
        plan_repo.init_db()
        cg_repo = SQLiteCodeGenRepository(self.db_file)
        cg_repo.init_db()
        ws_repo = SQLiteWorkspaceRepository(self.db_file)
        ws_repo.init_db()
        ws_storage = LocalWorkspaceStorage(self.ws_dir)
        dbg_repo = SQLiteDebugRepository(self.db_file)
        dbg_repo.init_db()

        app = create_app()
        app.dependency_overrides[get_project_repository] = lambda: proj_repo
        app.dependency_overrides[get_user_repository] = lambda: user_repo
        app.dependency_overrides[get_plan_repository] = lambda: plan_repo
        app.dependency_overrides[get_codegen_repository] = lambda: cg_repo
        app.dependency_overrides[get_workspace_repository] = lambda: ws_repo
        app.dependency_overrides[get_workspace_storage] = lambda: ws_storage
        app.dependency_overrides[get_debug_repository] = lambda: dbg_repo
        self._app = app
        return TestClient(app)

    def _register_user(self, email: str, password: str = "Password123!") -> tuple[str, dict[str, str]]:
        res = self.client.post("/api/auth/register", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}

    def test_health_and_readiness_endpoints(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")

        ready = self.client.get("/api/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["status"], "ready")
        self.assertEqual(ready.json()["checks"]["database"], "ok")

    def test_production_config_validation_blocks_insecure_defaults(self) -> None:
        with self.assertRaises(RuntimeError):
            Settings(
                _env_file=None,
                environment="production",
                cors_origins="*",
                local_auth_secret="x" * 40,
                database_url="postgresql://u:p@localhost:5432/db",
                supabase_url="https://demo.supabase.co",
                supabase_service_role_key="service-role",
            ).validate_production_config()

        with self.assertRaises(RuntimeError):
            Settings(
                _env_file=None,
                environment="production",
                cors_origins="https://app.example.com",
                local_auth_secret="",
                database_url="postgresql://u:p@localhost:5432/db",
                supabase_url="https://demo.supabase.co",
                supabase_service_role_key="service-role",
            ).validate_production_config()

        # Missing DATABASE_URL blocked in production
        with self.assertRaises(RuntimeError):
            Settings(
                _env_file=None,
                environment="production",
                cors_origins="https://app.example.com",
                supabase_url="https://demo.supabase.co",
                supabase_anon_key="anon-key",
                supabase_service_role_key="service-role",
            ).validate_production_config()

        # Missing Supabase Storage config blocked in production
        with self.assertRaises(RuntimeError):
            Settings(
                _env_file=None,
                environment="production",
                cors_origins="https://app.example.com",
                database_url="postgresql://u:p@localhost:5432/db",
                supabase_url="https://demo.supabase.co",
                supabase_anon_key="anon-key",
            ).validate_production_config()

        # Valid production config with Supabase Postgres + Auth + Storage
        Settings(
            _env_file=None,
            environment="production",
            cors_origins="https://app.example.com",
            database_url="postgresql://u:p@localhost:5432/db",
            supabase_url="https://demo.supabase.co",
            supabase_anon_key="anon-key",
            supabase_service_role_key="service-role",
            supabase_storage_bucket="workspaces",
        ).validate_production_config()

    def test_rate_limiter_and_payload_size_guard(self) -> None:
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertIsNone(limiter.check("u1"))
        self.assertIsNone(limiter.check("u1"))
        self.assertIsNotNone(limiter.check("u1"))

        oversized = self.client.post(
            "/api/auth/login",
            headers={"Content-Length": str(3_000_000)},
            json={"email": "a@example.com", "password": "Password123!"},
        )
        self.assertEqual(oversized.status_code, 413)

    def test_unauthenticated_requests_rejected(self) -> None:
        self.assertEqual(self.client.get("/api/projects").status_code, 401)
        self.assertEqual(self.client.get("/api/plans").status_code, 401)
        self.assertEqual(self.client.get("/api/codegen/sessions").status_code, 401)
        self.assertEqual(self.client.get("/api/workspaces").status_code, 401)
        self.assertEqual(self.client.get("/api/debug/scans").status_code, 401)

    def test_full_end_to_end_workflow_and_isolation(self) -> None:
        user_a_id, hdr_a = self._register_user("alpha@example.com")
        _, hdr_b = self._register_user("beta@example.com")

        # Phase 2: Project CRUD
        proj_res = self.client.post(
            "/api/projects",
            headers=hdr_a,
            json={
                "name": "BuilderApp",
                "description": "End-to-end test project",
                "category": "Developer Tools",
                "tech_stack": ["React", "FastAPI"],
                "status": "Planning",
            },
        )
        self.assertEqual(proj_res.status_code, 201)
        proj_id = proj_res.json()["id"]
        self.assertEqual(proj_res.json()["owner_id"], user_a_id)
        self.assertEqual(self.client.get(f"/api/projects/{proj_id}", headers=hdr_b).status_code, 404)

        # Phase 4: Plan generation + save
        gen_plan = self.client.post(
            "/api/plans/generate",
            headers=hdr_a,
            json={
                "project_id": proj_id,
                "idea": "BuilderApp",
                "description": "End-to-end test project description",
                "complexity": "Beginner",
            },
        )
        self.assertEqual(gen_plan.status_code, 200)
        plan_payload = gen_plan.json()
        self.assertTrue(plan_payload["is_demo"])
        self.assertEqual(len(plan_payload["plan"]), 17)

        saved_plan = self.client.post(
            "/api/plans",
            headers=hdr_a,
            json={
                "project_id": proj_id,
                "idea": plan_payload["idea"],
                "description": plan_payload["description"],
                "complexity": plan_payload["complexity"],
                "provider_mode": plan_payload["provider_mode"],
                "is_demo": plan_payload["is_demo"],
                "plan": plan_payload["plan"],
            },
        )
        self.assertEqual(saved_plan.status_code, 201)
        plan_id = saved_plan.json()["id"]

        # Phase 5: Codegen + approve + ZIP
        cg = self.client.post(
            "/api/codegen/generate",
            headers=hdr_a,
            json={"plan_id": plan_id, "target_scope": "Milestone 1", "tech_stack": ["Python"]},
        )
        self.assertEqual(cg.status_code, 201)
        sid = cg.json()["id"]
        self.assertEqual(self.client.get(f"/api/codegen/sessions/{sid}/download", headers=hdr_a).status_code, 400)
        self.assertEqual(self.client.post(f"/api/codegen/sessions/{sid}/approve", headers=hdr_a).status_code, 200)
        cg_zip = self.client.get(f"/api/codegen/sessions/{sid}/download", headers=hdr_a)
        self.assertEqual(cg_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(cg_zip.content), "r") as zf:
            self.assertIn("README.md", zf.namelist())

        # Phase 6: Workspace import, edit, persistence across restart, ZIP export
        ws = self.client.post(
            "/api/workspaces/import",
            headers=hdr_a,
            json={"session_id": sid, "name": "E2E Workspace"},
        )
        self.assertEqual(ws.status_code, 201)
        wid = ws.json()["id"]
        self.assertEqual(self.client.get(f"/api/workspaces/{wid}", headers=hdr_b).status_code, 404)

        self.assertEqual(
            self.client.post(
                f"/api/workspaces/{wid}/file",
                headers=hdr_a,
                json={"path": "check.py", "content": "def f():\n    try:\n        return 1\n    except:\n        return 0\n"},
            ).status_code,
            201,
        )

        # Simulated backend restart
        client2 = self._build_client()
        self.assertIn("except:", client2.get(f"/api/workspaces/{wid}/file?path=check.py", headers=hdr_a).json()["content"])

        # Phase 7: Debug scan, diff, reject, approve, apply, restore
        scan = client2.post("/api/debug/scans", headers=hdr_a, json={"workspace_id": wid})
        self.assertEqual(scan.status_code, 201)
        bare_finding = next(
            f for f in scan.json()["findings"] if f["file_path"] == "check.py" and "Bare except" in f["title"]
        )
        fid = bare_finding["id"]
        self.assertEqual(bare_finding["line_start"], 4)

        self.assertEqual(client2.post(f"/api/debug/findings/{fid}/fix", headers=hdr_a).status_code, 200)
        self.assertEqual(client2.post(f"/api/debug/findings/{fid}/decision", headers=hdr_a, json={"decision": "approve"}).status_code, 200)
        self.assertEqual(client2.post(f"/api/debug/findings/{fid}/apply", headers=hdr_a).status_code, 200)

        versions = client2.get(f"/api/workspaces/{wid}/versions?path=check.py", headers=hdr_a).json()
        self.assertEqual(len(versions), 1)
        self.assertEqual(
            client2.post(f"/api/workspaces/{wid}/versions/{versions[0]['id']}/restore", headers=hdr_a).status_code,
            200,
        )
        self.assertEqual(client2.get(f"/api/debug/scans/{scan.json()['id']}", headers=hdr_b).status_code, 404)

    def test_security_limits_traversal_and_provider_errors(self) -> None:
        _, hdr_a = self._register_user("sec@example.com")
        for bad in ["../secret.txt", "/etc/passwd", "C:\\Windows\\win.ini", ".env", "CON.txt"]:
            with self.assertRaises(ValueError):
                validate_safe_relative_path(bad)

        with self.assertRaises(ValueError):
            GeneratedFileItem(path="big.txt", content="x" * (MAX_FILE_BYTES + 1), language="text")
        with self.assertRaises(ValueError):
            validate_session_limits(
                [GeneratedFileItem(path=f"f{i}.txt", content="ok", language="text") for i in range(MAX_FILES_PER_SESSION + 1)]
            )

        storage = LocalWorkspaceStorage(self.ws_dir)
        with self.assertRaises(ValueError):
            storage.import_files(
                "u1",
                "w1",
                [GeneratedFileItem(path=f"f{i}.txt", content="ok", language="text") for i in range(MAX_WORKSPACE_FILES + 1)],
            )
        self.assertIn("[REDACTED_SECRET]", redact_secrets("token=sk-1234567890abcdef1234567890"))

        class BrokenProvider:
            mode = "ollama"
            async def generate_plan(self, idea, description, complexity):
                raise AIProviderError("Provider offline", status_code=503)
            async def generate_code(self, plan, target_scope, tech_stack):
                raise AIProviderError("Provider offline", status_code=503)

        self._app.dependency_overrides[get_ai_planner_provider] = lambda: BrokenProvider()
        self._app.dependency_overrides[get_ai_codegen_provider] = lambda: BrokenProvider()
        err = self.client.post(
            "/api/plans/generate",
            headers=hdr_a,
            json={"idea": "Test", "description": "Valid description here", "complexity": "Beginner"},
        )
        self.assertEqual(err.status_code, 503)
        self._app.dependency_overrides.pop(get_ai_planner_provider)
        self._app.dependency_overrides.pop(get_ai_codegen_provider)


if __name__ == "__main__":
    unittest.main()
