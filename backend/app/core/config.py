import secrets
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)
_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "AI Project Builder API"
    app_version: str = "0.1.0"
    environment: str = "development"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    sqlite_db_path: str = "./data/ai_project_builder.db"
    database_url: str = ""
    workspace_storage_dir: str = "./data/workspaces"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "workspaces"
    local_auth_secret: str = ""
    auth_token_expire_minutes: int = 1440
    ai_rate_limit_per_minute: int = 20
    max_request_body_bytes: int = 2_500_000

    # AI Planner provider configuration ("demo", "ollama", or "openai_compatible")
    ai_provider: str = "demo"
    ai_timeout_seconds: float = 45.0
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2"
    ai_api_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""

    model_config = SettingsConfigDict(
        env_file=_BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def is_supabase_configured(self) -> bool:
        """Return True when Supabase URL and anon/publishable key are set."""
        return bool(self.supabase_url.strip() and self.supabase_anon_key.strip())

    @property
    def is_postgres_configured(self) -> bool:
        """Return True when a PostgreSQL DATABASE_URL is configured."""
        return bool(self.database_url.strip())

    @property
    def is_supabase_storage_configured(self) -> bool:
        """Return True when Supabase Storage URL and service-role key are configured."""
        return bool(
            self.supabase_url.strip()
            and self.supabase_service_role_key.strip()
            and self.supabase_storage_bucket.strip()
        )

    @property
    def database_mode(self) -> str:
        return "postgresql" if self.is_postgres_configured else "sqlite"

    @property
    def storage_mode(self) -> str:
        return "supabase_storage" if self.is_supabase_storage_configured else "local"

    @property
    def effective_local_auth_secret(self) -> str:
        """Return configured LOCAL_AUTH_SECRET or an ephemeral secret in dev/test."""
        configured = self.local_auth_secret.strip()
        if configured:
            return configured
        if self.is_production:
            raise RuntimeError(
                "LOCAL_AUTH_SECRET must be explicitly set in production when Supabase is not configured."
            )
        return _EPHEMERAL_DEV_SECRET

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def validate_production_config(self) -> None:
        """Fail fast on insecure or incomplete production configuration."""
        if not self.is_production:
            return

        if not self.is_supabase_configured:
            secret = self.local_auth_secret.strip()
            if len(secret) < 32 or "change" in secret.lower():
                raise RuntimeError(
                    "Production startup blocked: configure Supabase Auth or set a strong LOCAL_AUTH_SECRET (>= 32 chars)."
                )

        if not self.is_postgres_configured:
            raise RuntimeError(
                "Production startup blocked: DATABASE_URL must be configured for PostgreSQL persistence."
            )

        if not self.is_supabase_storage_configured:
            raise RuntimeError(
                "Production startup blocked: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_STORAGE_BUCKET must be configured."
            )

        origins = self.cors_origin_list
        if not origins or "*" in origins:
            raise RuntimeError(
                "Production startup blocked: CORS_ORIGINS must list explicit origins and cannot contain '*'."
            )


settings = Settings()
