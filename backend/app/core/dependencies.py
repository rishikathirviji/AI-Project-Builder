from functools import lru_cache

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.auth import AuthenticatedUser, verify_access_token
from app.core.config import settings
from app.db.codegen_repository import CodeGenRepository, SQLiteCodeGenRepository
from app.db.debug_repository import SQLiteDebugRepository
from app.db.plan_repository import PlanRepository, SQLitePlanRepository
from app.db.postgres_repositories import (
    PostgresCodeGenRepository,
    PostgresDebugRepository,
    PostgresPlanRepository,
    PostgresProjectRepository,
    PostgresWorkspaceRepository,
)
from app.db.repository import ProjectRepository, SQLiteProjectRepository
from app.db.user_repository import SQLiteUserRepository
from app.db.workspace_repository import SQLiteWorkspaceRepository
from app.services.supabase_storage import SupabaseWorkspaceStorage
from app.services.workspace_storage import LocalWorkspaceStorage

bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def get_project_repository() -> ProjectRepository:
    """Return PostgreSQL repository when DATABASE_URL is set, else SQLite."""
    if settings.is_postgres_configured:
        return PostgresProjectRepository(settings.database_url)
    repo = SQLiteProjectRepository(settings.sqlite_db_path)
    repo.init_db()
    return repo


@lru_cache(maxsize=1)
def get_plan_repository() -> PlanRepository:
    """Return PostgreSQL plan repository when DATABASE_URL is set, else SQLite."""
    if settings.is_postgres_configured:
        return PostgresPlanRepository(settings.database_url)
    repo = SQLitePlanRepository(settings.sqlite_db_path)
    repo.init_db()
    return repo


@lru_cache(maxsize=1)
def get_codegen_repository() -> CodeGenRepository:
    """Return PostgreSQL codegen repository when DATABASE_URL is set, else SQLite."""
    if settings.is_postgres_configured:
        return PostgresCodeGenRepository(settings.database_url)
    repo = SQLiteCodeGenRepository(settings.sqlite_db_path)
    repo.init_db()
    return repo


@lru_cache(maxsize=1)
def get_user_repository() -> SQLiteUserRepository:
    """Return the local development user repository instance."""
    repo = SQLiteUserRepository(settings.sqlite_db_path)
    repo.init_db()
    return repo


@lru_cache(maxsize=1)
def get_workspace_repository() -> SQLiteWorkspaceRepository | PostgresWorkspaceRepository:
    """Return PostgreSQL workspace repository when DATABASE_URL is set, else SQLite."""
    if settings.is_postgres_configured:
        return PostgresWorkspaceRepository(settings.database_url)
    repo = SQLiteWorkspaceRepository(settings.sqlite_db_path)
    repo.init_db()
    return repo


@lru_cache(maxsize=1)
def get_workspace_storage() -> LocalWorkspaceStorage | SupabaseWorkspaceStorage:
    """Return Supabase Storage adapter when configured, else isolated local storage."""
    if settings.is_supabase_storage_configured:
        return SupabaseWorkspaceStorage(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
            bucket=settings.supabase_storage_bucket,
        )
    return LocalWorkspaceStorage(settings.workspace_storage_dir)


@lru_cache(maxsize=1)
def get_debug_repository() -> SQLiteDebugRepository | PostgresDebugRepository:
    """Return PostgreSQL debug repository when DATABASE_URL is set, else SQLite."""
    if settings.is_postgres_configured:
        return PostgresDebugRepository(settings.database_url)
    repo = SQLiteDebugRepository(settings.sqlite_db_path)
    repo.init_db()
    return repo


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    """Require and verify a Bearer token, returning the authenticated user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await verify_access_token(credentials.credentials)


def get_current_owner_id(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> str:
    """
    Resolve the authenticated owner ID strictly from the verified token.

    Never trust client-provided ownership fields.
    """
    return current_user.id
