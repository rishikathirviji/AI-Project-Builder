import json
from typing import Protocol

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.plan import (
    PlanMilestone,
    PlanSections,
    PlanTaskItem,
    ProjectComplexity,
)


class AIProviderError(Exception):
    """Raised when an AI provider fails, times out, or returns invalid output."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AIPlannerProvider(Protocol):
    """Modular interface for AI project planning providers."""

    mode: str

    async def generate_plan(
        self, idea: str, description: str, complexity: ProjectComplexity
    ) -> tuple[PlanSections, str, bool]: ...


def _build_system_prompt(complexity: ProjectComplexity) -> str:
    return (
        "You are a senior software architect. Return ONLY valid JSON (no markdown fences) "
        f"for a {complexity}-level software project plan with these exact keys: "
        "project_overview (string), problem_statement (string), proposed_solution (string), "
        "target_users (array of strings), core_features (array of strings), "
        "optional_features (array of strings), recommended_tech_stack (array of strings), "
        "frontend_architecture (string), backend_architecture (string), database_design (string), "
        "api_endpoint_suggestions (array of strings), folder_structure (string), "
        "development_milestones (array of {title, description, tasks: string[]}), "
        "task_checklist (array of {id, title, milestone, completed: false}), "
        "testing_strategy (string), deployment_suggestions (string), "
        "potential_challenges (array of strings). Keep explanations beginner-friendly and practical."
    )


def _extract_json_object(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in model output")
    return json.loads(cleaned[start : end + 1])


class DemoAIPlannerProvider:
    """Deterministic template planner used when no live AI provider is configured."""

    mode = "demo"

    async def generate_plan(
        self, idea: str, description: str, complexity: ProjectComplexity
    ) -> tuple[PlanSections, str, bool]:
        stack_by_complexity = {
            "Beginner": ["React", "TypeScript", "Tailwind CSS", "FastAPI", "SQLite"],
            "Intermediate": ["React", "TypeScript", "Tailwind CSS", "FastAPI", "PostgreSQL (Supabase)", "Docker"],
            "Advanced": ["React", "TypeScript", "Tailwind CSS", "FastAPI", "PostgreSQL (Supabase)", "Redis", "Docker", "GitHub Actions"],
        }
        milestones = [
            PlanMilestone(
                title="Milestone 1: Foundation & Setup",
                description=f"Initialize repository, environment configuration, and core skeleton for {idea}.",
                tasks=[
                    "Set up frontend and backend project structure",
                    "Configure environment variables and linting",
                    "Implement health-check endpoint",
                ],
            ),
            PlanMilestone(
                title="Milestone 2: Authentication & Data Model",
                description="Create database tables, ownership rules, and user authentication.",
                tasks=[
                    "Design core database schema and indexes",
                    "Implement user sign up, login, and token verification",
                    "Enforce per-user ownership checks on API routes",
                ],
            ),
            PlanMilestone(
                title="Milestone 3: Core Feature Implementation",
                description=f"Build the primary user workflows described for {idea}.",
                tasks=[
                    "Implement primary backend CRUD and business logic endpoints",
                    "Build responsive frontend views, forms, and error states",
                    "Connect frontend UI to backend APIs",
                ],
            ),
            PlanMilestone(
                title="Milestone 4: Testing & Deployment",
                description="Verify reliability, security, and deploy to free/open-source hosting.",
                tasks=[
                    "Write backend API and ownership isolation tests",
                    "Run frontend TypeScript and production build checks",
                    "Deploy frontend and backend with environment secrets",
                ],
            ),
        ]

        checklist: list[PlanTaskItem] = []
        counter = 1
        for ms in milestones:
            for task in ms.tasks:
                checklist.append(
                    PlanTaskItem(
                        id=f"task-{counter}",
                        title=task,
                        milestone=ms.title,
                        completed=False,
                    )
                )
                counter += 1

        plan = PlanSections(
            project_overview=(
                f"{idea} ({complexity} scope): {description} "
                "This plan breaks the build into clear, incremental milestones suitable for steady execution."
            ),
            problem_statement=(
                f"Users who need {idea.lower()} currently lack a focused, easy-to-use workflow "
                "that organizes inputs, tracks progress, and keeps data isolated per account."
            ),
            proposed_solution=(
                f"Build a web application for {idea} with a clean React + TypeScript frontend, "
                "a FastAPI REST backend with strict input validation, and persistent per-user storage."
            ),
            target_users=[
                "Individual builders and learners looking for a structured workflow",
                "Small teams collaborating on early-stage software ideas",
                "Developers wanting clean API-driven project tracking",
            ],
            core_features=[
                "Authenticated user workspace with session persistence",
                f"Core workflow for {idea}",
                "Create, view, edit, and delete records with validation",
                "Search and status filtering with loading and empty states",
            ],
            optional_features=[
                "Exporting summaries to Markdown or JSON",
                "Activity history and audit timestamps",
                "Keyboard shortcuts and customizable dashboard views",
            ],
            recommended_tech_stack=stack_by_complexity[complexity],
            frontend_architecture=(
                "Component-based React + TypeScript SPA with Tailwind CSS for responsive light/dark styling, "
                "an AuthContext for session state, and typed API client modules communicating with FastAPI."
            ),
            backend_architecture=(
                "Modular FastAPI application separating API routers, Pydantic validation schemas, "
                "authentication dependencies, and a repository layer for database access."
            ),
            database_design=(
                "Relational tables keyed by UUID primary keys with an owner_id foreign key referencing "
                "authenticated users, indexed by owner_id and status, and protected by Row Level Security."
            ),
            api_endpoint_suggestions=[
                "GET /api/health — Service health check",
                "POST /api/auth/login & POST /api/auth/register — Authentication",
                "GET /api/items & POST /api/items — List and create records",
                "GET /api/items/{id}, PUT /api/items/{id}, DELETE /api/items/{id} — Single-record operations",
            ],
            folder_structure=(
                "project-root/\n"
                "├── frontend/\n"
                "│   └── src/ (api/, components/, context/, types/)\n"
                "└── backend/\n"
                "    └── app/ (api/, core/, db/, schemas/, services/)"
            ),
            development_milestones=milestones,
            task_checklist=checklist,
            testing_strategy=(
                "Run TypeScript typechecking and Vite production builds on the frontend; "
                "use FastAPI TestClient to verify validation (422), unauthorized access (401), "
                "cross-user isolation (404), and full CRUD persistence."
            ),
            deployment_suggestions=(
                "Host the static frontend on Cloudflare Pages, Vercel, or Netlify; "
                "deploy the FastAPI backend on Render, Railway, or Fly.io with managed Supabase PostgreSQL."
            ),
            potential_challenges=[
                "Keeping client and server validation rules synchronized",
                "Preventing cross-user data leaks by deriving owner_id strictly from verified JWTs",
                "Handling external service timeouts and network failures gracefully",
            ],
        )
        return (
            plan,
            "Demo Mode (Template Planner — configure Ollama or an AI provider for live AI)",
            True,
        )


class OllamaAIPlannerProvider:
    """Free local open-source LLM provider via Ollama HTTP API."""

    mode = "ollama"

    async def generate_plan(
        self, idea: str, description: str, complexity: ProjectComplexity
    ) -> tuple[PlanSections, str, bool]:
        url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": settings.ollama_model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": _build_system_prompt(complexity)},
                {
                    "role": "user",
                    "content": f"Project Idea: {idea}\nDescription: {description}\nComplexity: {complexity}",
                },
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
                response = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise AIProviderError("Ollama request timed out", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                f"Unable to reach Ollama at {settings.ollama_base_url}",
                status_code=503,
            ) from exc

        if response.status_code != 200:
            raise AIProviderError(
                f"Ollama returned status {response.status_code}",
                status_code=502,
            )

        try:
            raw_content = response.json()["message"]["content"]
            parsed = _extract_json_object(raw_content)
            plan = PlanSections.model_validate(parsed)
        except (KeyError, ValueError, TypeError, ValidationError) as exc:
            raise AIProviderError(
                "Ollama returned an invalid plan structure",
                status_code=502,
            ) from exc

        return plan, f"Ollama ({settings.ollama_model})", False


class OpenAICompatibleAIPlannerProvider:
    """Provider for any OpenAI-compatible free/open-source endpoint."""

    mode = "openai_compatible"

    async def generate_plan(
        self, idea: str, description: str, complexity: ProjectComplexity
    ) -> tuple[PlanSections, str, bool]:
        base = settings.ai_api_base_url.strip().rstrip("/")
        model = settings.ai_model.strip()
        if not base or not model:
            raise AIProviderError(
                "AI_API_BASE_URL and AI_MODEL must be set for openai_compatible provider",
                status_code=503,
            )

        headers = {"Content-Type": "application/json"}
        if settings.ai_api_key.strip():
            headers["Authorization"] = f"Bearer {settings.ai_api_key.strip()}"

        payload = {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _build_system_prompt(complexity)},
                {
                    "role": "user",
                    "content": f"Project Idea: {idea}\nDescription: {description}\nComplexity: {complexity}",
                },
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
                response = await client.post(
                    f"{base}/chat/completions", headers=headers, json=payload
                )
        except httpx.TimeoutException as exc:
            raise AIProviderError("AI provider request timed out", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                "Unable to connect to configured AI provider",
                status_code=503,
            ) from exc

        if response.status_code != 200:
            raise AIProviderError(
                f"AI provider returned status {response.status_code}",
                status_code=502,
            )

        try:
            raw_content = response.json()["choices"][0]["message"]["content"]
            parsed = _extract_json_object(raw_content)
            plan = PlanSections.model_validate(parsed)
        except (KeyError, IndexError, ValueError, TypeError, ValidationError) as exc:
            raise AIProviderError(
                "AI provider returned an invalid plan structure",
                status_code=502,
            ) from exc

        return plan, f"OpenAI-Compatible ({model})", False


def get_ai_planner_provider() -> AIPlannerProvider:
    """Select the configured AI planner provider (defaults to Demo Mode)."""
    provider = settings.ai_provider.strip().lower()
    if provider == "ollama":
        return OllamaAIPlannerProvider()
    if provider == "openai_compatible":
        return OpenAICompatibleAIPlannerProvider()
    if provider in ("", "demo"):
        return DemoAIPlannerProvider()
    raise AIProviderError(
        f"Unsupported AI_PROVIDER '{settings.ai_provider}'. Use 'demo', 'ollama', or 'openai_compatible'.",
        status_code=503,
    )
