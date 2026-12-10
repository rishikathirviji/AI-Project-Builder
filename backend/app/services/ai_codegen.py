from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.schemas.codegen import (
    GeneratedFileItem,
    validate_session_limits,
)
from app.schemas.plan import SavedPlanResponse
from app.services.ai_planner import AIProviderError, _extract_json_object


class _CodeGenPayload(BaseModel):
    files: list[GeneratedFileItem]


class AICodeGenProvider(Protocol):
    """Modular interface for AI code generation providers."""

    mode: str

    async def generate_code(
        self,
        plan: SavedPlanResponse,
        target_scope: str,
        tech_stack: list[str],
    ) -> tuple[list[GeneratedFileItem], str, bool]: ...


def _build_codegen_prompt(
    plan: SavedPlanResponse, target_scope: str, tech_stack: list[str]
) -> str:
    return (
        "You are a senior full-stack software engineer. Return ONLY valid JSON (no markdown fences) "
        'with the exact shape {"files": [{"path": "...", "language": "...", "content": "..."}]}. '
        "Generate a clean, modular starter codebase (at most 15 files) for:\n"
        f"- Project Idea: {plan.idea}\n"
        f"- Description: {plan.description}\n"
        f"- Selected Milestone/Feature: {target_scope}\n"
        f"- Technology Stack: {', '.join(tech_stack)}\n"
        "Rules:\n"
        "- Use safe relative paths only (no leading '/', no '..').\n"
        "- Include README.md with setup instructions and .env.example with placeholder keys only.\n"
        "- NEVER include real secrets or credentials."
    )


def _validate_generated_files(raw_text: str) -> list[GeneratedFileItem]:
    parsed = _extract_json_object(raw_text)
    payload = _CodeGenPayload.model_validate(parsed)
    validate_session_limits(payload.files)
    return payload.files


class DemoAICodeGenProvider:
    """Deterministic template code generator used when no live AI provider is configured."""

    mode = "demo"

    async def generate_code(
        self,
        plan: SavedPlanResponse,
        target_scope: str,
        tech_stack: list[str],
    ) -> tuple[list[GeneratedFileItem], str, bool]:
        slug = "".join(c.lower() if c.isalnum() else "-" for c in plan.idea).strip("-") or "app"
        stack_str = ", ".join(tech_stack)

        files = [
            GeneratedFileItem(
                path="README.md",
                language="markdown",
                content=(
                    f"# {plan.idea}\n\n"
                    f"> **Note:** Generated in Demo Mode (template scaffold, not live AI).\n\n"
                    f"## Scope\n{target_scope}\n\n"
                    f"## Technology Stack\n{stack_str}\n\n"
                    "## Setup\n"
                    "1. Copy `.env.example` to `.env` and fill in your local values.\n"
                    "2. Install backend dependencies: `pip install -r backend/requirements.txt`.\n"
                    "3. Run backend: `uvicorn app.main:app --reload`.\n"
                    "4. Install frontend dependencies: `cd frontend && npm install && npm run dev`.\n"
                ),
            ),
            GeneratedFileItem(
                path=".env.example",
                language="ini",
                content=(
                    "# Replace placeholder values locally; never commit .env\n"
                    f"APP_NAME={plan.idea}\n"
                    "API_PORT=8000\n"
                    "DATABASE_URL=sqlite:///./app.db\n"
                ),
            ),
            GeneratedFileItem(
                path="backend/requirements.txt",
                language="text",
                content="fastapi>=0.115.0,<1.0.0\nuvicorn[standard]>=0.32.0,<1.0.0\npydantic>=2.9.0,<3.0.0\n",
            ),
            GeneratedFileItem(
                path="backend/app/main.py",
                language="python",
                content=(
                    "from fastapi import FastAPI\n"
                    "from pydantic import BaseModel\n\n"
                    f"app = FastAPI(title=\"{plan.idea} API\")\n\n\n"
                    "class ItemCreate(BaseModel):\n"
                    "    title: str\n"
                    "    description: str = \"\"\n\n\n"
                    "@app.get(\"/api/health\")\n"
                    "def health() -> dict[str, str]:\n"
                    "    return {\"status\": \"ok\"}\n\n\n"
                    "@app.post(\"/api/items\", status_code=201)\n"
                    "def create_item(payload: ItemCreate) -> dict[str, str]:\n"
                    "    return {\"title\": payload.title, \"description\": payload.description}\n"
                ),
            ),
            GeneratedFileItem(
                path="frontend/package.json",
                language="json",
                content=(
                    "{\n"
                    f'  "name": "{slug}-frontend",\n'
                    '  "private": true,\n'
                    '  "version": "0.1.0",\n'
                    '  "type": "module",\n'
                    '  "scripts": {\n'
                    '    "dev": "vite",\n'
                    '    "build": "vite build"\n'
                    "  },\n"
                    '  "dependencies": {\n'
                    '    "react": "^18.3.1",\n'
                    '    "react-dom": "^18.3.1"\n'
                    "  },\n"
                    '  "devDependencies": {\n'
                    '    "typescript": "^5.6.0",\n'
                    '    "vite": "^6.0.0"\n'
                    "  }\n"
                    "}\n"
                ),
            ),
            GeneratedFileItem(
                path="frontend/src/App.tsx",
                language="typescript",
                content=(
                    "import { useState } from 'react';\n\n"
                    "export function App() {\n"
                    "  const [status, setStatus] = useState('Ready');\n\n"
                    "  return (\n"
                    "    <main style={{ fontFamily: 'sans-serif', padding: '2rem' }}>\n"
                    f"      <h1>{plan.idea}</h1>\n"
                    f"      <p>Milestone / Feature: {target_scope}</p>\n"
                    "      <p>Status: {status}</p>\n"
                    "      <button onClick={() => setStatus('Active')}>Activate</button>\n"
                    "    </main>\n"
                    "  );\n"
                    "}\n\n"
                    "export default App;\n"
                ),
            ),
        ]
        validate_session_limits(files)
        return (
            files,
            "Demo Mode (Template Code Generator — configure Ollama or an AI provider for live AI)",
            True,
        )


class OllamaAICodeGenProvider:
    """Local open-source LLM code generator via Ollama."""

    mode = "ollama"

    async def generate_code(
        self,
        plan: SavedPlanResponse,
        target_scope: str,
        tech_stack: list[str],
    ) -> tuple[list[GeneratedFileItem], str, bool]:
        url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": settings.ollama_model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": _build_codegen_prompt(plan, target_scope, tech_stack)},
                {"role": "user", "content": f"Generate the starter source files for {target_scope}."},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
                response = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise AIProviderError("Ollama code generation timed out", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                f"Unable to reach Ollama at {settings.ollama_base_url}",
                status_code=503,
            ) from exc

        if response.status_code != 200:
            raise AIProviderError(f"Ollama returned status {response.status_code}", status_code=502)

        try:
            raw_content = response.json()["message"]["content"]
            files = _validate_generated_files(raw_content)
        except (KeyError, ValueError, TypeError, ValidationError) as exc:
            raise AIProviderError(
                f"Ollama returned invalid or unsafe generated files: {exc}",
                status_code=502,
            ) from exc

        return files, f"Ollama ({settings.ollama_model})", False


class OpenAICompatibleAICodeGenProvider:
    """OpenAI-compatible code generator."""

    mode = "openai_compatible"

    async def generate_code(
        self,
        plan: SavedPlanResponse,
        target_scope: str,
        tech_stack: list[str],
    ) -> tuple[list[GeneratedFileItem], str, bool]:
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
                {"role": "system", "content": _build_codegen_prompt(plan, target_scope, tech_stack)},
                {"role": "user", "content": f"Generate the starter source files for {target_scope}."},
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
            raise AIProviderError("Unable to connect to configured AI provider", status_code=503) from exc

        if response.status_code != 200:
            raise AIProviderError(f"AI provider returned status {response.status_code}", status_code=502)

        try:
            raw_content = response.json()["choices"][0]["message"]["content"]
            files = _validate_generated_files(raw_content)
        except (KeyError, IndexError, ValueError, TypeError, ValidationError) as exc:
            raise AIProviderError(
                f"AI provider returned invalid or unsafe generated files: {exc}",
                status_code=502,
            ) from exc

        return files, f"OpenAI-Compatible ({model})", False


def get_ai_codegen_provider() -> AICodeGenProvider:
    """Select the configured AI code generation provider (defaults to Demo Mode)."""
    provider = settings.ai_provider.strip().lower()
    if provider == "ollama":
        return OllamaAICodeGenProvider()
    if provider == "openai_compatible":
        return OpenAICompatibleAICodeGenProvider()
    if provider in ("", "demo"):
        return DemoAICodeGenProvider()
    raise AIProviderError(
        f"Unsupported AI_PROVIDER '{settings.ai_provider}'.",
        status_code=503,
    )
