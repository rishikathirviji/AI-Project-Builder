import sqlite3
from pathlib import Path

from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.db.postgres_repositories import get_postgres_pool

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Return service liveness metadata."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
    }


@router.get("/ready")
async def readiness_check(response: Response) -> dict[str, object]:
    """Verify database connectivity and workspace storage readiness."""
    checks: dict[str, str] = {}
    ready = True

    if settings.is_postgres_configured:
        try:
            with get_postgres_pool(settings.database_url).connection() as conn:
                conn.execute("SELECT 1").fetchone()
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "unavailable"
            ready = False
    else:
        try:
            db_path = Path(settings.sqlite_db_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(db_path) as conn:
                conn.execute("SELECT 1").fetchone()
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "unavailable"
            ready = False

    if settings.is_supabase_storage_configured:
        checks["workspace_storage"] = "configured"
    else:
        try:
            ws_dir = Path(settings.workspace_storage_dir)
            ws_dir.mkdir(parents=True, exist_ok=True)
            checks["workspace_storage"] = "ok"
        except Exception:
            checks["workspace_storage"] = "unavailable"
            ready = False

    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "degraded",
        "database_mode": settings.database_mode,
        "storage_mode": settings.storage_mode,
        "supabase_configured": settings.is_supabase_configured,
        "auth_mode": "supabase" if settings.is_supabase_configured else "local",
        "ai_provider": settings.ai_provider,
        "checks": checks,
    }
