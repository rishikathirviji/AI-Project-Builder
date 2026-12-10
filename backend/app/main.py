import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.codegen import router as codegen_router
from app.api.debug import router as debug_router
from app.api.health import router as health_router
from app.api.plans import router as plans_router
from app.api.projects import router as projects_router
from app.api.workspaces import router as workspaces_router
from app.core.config import settings
from app.core.dependencies import (
    get_codegen_repository,
    get_debug_repository,
    get_plan_repository,
    get_project_repository,
    get_user_repository,
    get_workspace_repository,
    get_workspace_storage,
)
from app.db.postgres_repositories import close_postgres_pools
from app.services.supabase_storage import StorageServiceError

logger = logging.getLogger("ai_project_builder")
if not logger.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Validate production settings and initialize application resources."""
    settings.validate_production_config()
    get_project_repository().init_db()
    get_user_repository().init_db()
    get_plan_repository().init_db()
    get_codegen_repository().init_db()
    get_workspace_repository().init_db()
    get_debug_repository().init_db()
    logger.info("Application startup complete (env=%s)", settings.environment)
    yield
    storage = get_workspace_storage()
    if hasattr(storage, "close"):
        storage.close()
    close_postgres_pools()
    logger.info("Application shutdown complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings.validate_production_config()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    @application.middleware("http")
    async def request_guard_and_logging(request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={
                            "error": {
                                "code": status.HTTP_413_CONTENT_TOO_LARGE,
                                "message": "Request payload exceeds maximum allowed size",
                            }
                        },
                    )
            except ValueError:
                pass

        start = time.monotonic()
        response = await call_next(request)
        elapsed_ms = (time.monotonic() - start) * 1000
        # Never log Authorization headers, tokens, or request/response bodies
        logger.info(
            "%s %s -> %s (%.1fms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.status_code, "message": exc.detail}},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in err["loc"] if part != "body"),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": status.HTTP_422_UNPROCESSABLE_ENTITY,
                    "message": "Validation failed",
                    "details": errors,
                }
            },
        )

    @application.exception_handler(StorageServiceError)
    async def storage_exception_handler(_: Request, exc: StorageServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": {
                    "code": status.HTTP_503_SERVICE_UNAVAILABLE,
                    "message": str(exc),
                }
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": status.HTTP_500_INTERNAL_SERVER_ERROR,
                    "message": "Internal server error",
                }
            },
        )

    application.include_router(health_router, prefix="/api")
    application.include_router(auth_router, prefix="/api")
    application.include_router(projects_router, prefix="/api")
    application.include_router(plans_router, prefix="/api")
    application.include_router(codegen_router, prefix="/api")
    application.include_router(workspaces_router, prefix="/api")
    application.include_router(debug_router, prefix="/api")

    return application


app = create_app()
