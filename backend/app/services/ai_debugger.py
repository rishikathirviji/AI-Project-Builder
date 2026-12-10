import ast
import difflib
import json
import re
from pathlib import PurePosixPath

import httpx

from app.core.config import settings
from app.schemas.debug import DebugFindingResponse
from app.services.ai_planner import AIProviderError, _extract_json_object
from app.services.workspace_storage import LocalWorkspaceStorage

SUPPORTED_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".json",
    ".html", ".css", ".sql", ".md", ".txt", ".yml", ".yaml", ".toml",
}

EXCLUDED_DIRS = {
    "node_modules", ".git", ".venv", "venv", "__pycache__",
    "dist", "build", ".pytest_cache", ".next",
}

_SECRET_FILENAME_PATTERNS = ("secret", "credential", "id_rsa", ".pem", ".key")
_SECRET_VALUE_RE = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)


def is_excluded_path(rel_path: str) -> bool:
    """Return True if path is an excluded directory, secret, or unsupported file."""
    parts = PurePosixPath(rel_path).parts
    if any(part in EXCLUDED_DIRS for part in parts):
        return True
    name = parts[-1].lower()
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if any(pat in name for pat in _SECRET_FILENAME_PATTERNS):
        return True
    suffix = PurePosixPath(name).suffix.lower()
    return suffix not in SUPPORTED_EXTENSIONS


def redact_secrets(text: str) -> str:
    """Redact obvious secret tokens before sending code to an AI provider."""
    return _SECRET_VALUE_RE.sub("[REDACTED_SECRET]", text)


def run_static_checks(rel_path: str, content: str) -> list[dict]:
    """Run deterministic, non-executing static checks for supported languages."""
    findings: list[dict] = []
    suffix = PurePosixPath(rel_path).suffix.lower()

    if suffix == ".py":
        try:
            tree = ast.parse(content, filename=rel_path)
        except SyntaxError as exc:
            findings.append(
                {
                    "file_path": rel_path,
                    "line_start": exc.lineno,
                    "line_end": exc.lineno,
                    "severity": "Critical",
                    "source": "static",
                    "title": f"Python Syntax Error: {exc.msg}",
                    "explanation": (
                        f"Python could not parse `{rel_path}` at line {exc.lineno}: {exc.msg}. "
                        "A syntax error prevents the file from running."
                    ),
                    "suggested_correction": "Fix the syntax near the reported line (check colons, parentheses, quotes, or indentation).",
                    "confidence": "High",
                }
            )
            return findings

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                findings.append(
                    {
                        "file_path": rel_path,
                        "line_start": node.lineno,
                        "line_end": node.lineno,
                        "severity": "Medium",
                        "source": "static",
                        "title": "Bare except clause",
                        "explanation": (
                            "Using `except:` without specifying an exception type catches system exits "
                            "and keyboard interrupts, making bugs harder to diagnose."
                        ),
                        "suggested_correction": "Replace `except:` with `except Exception as exc:`.",
                        "confidence": "High",
                    }
                )
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("eval", "exec")
            ):
                findings.append(
                    {
                        "file_path": rel_path,
                        "line_start": node.lineno,
                        "line_end": node.lineno,
                        "severity": "High",
                        "source": "static",
                        "title": f"Use of dynamic code execution `{node.func.id}()`",
                        "explanation": (
                            f"Calling `{node.func.id}()` can execute arbitrary strings as code and "
                            "creates a security risk if any input is user-controlled."
                        ),
                        "suggested_correction": "Use safe parsing (such as `json.loads` or `ast.literal_eval`) instead.",
                        "confidence": "High",
                    }
                )

    elif suffix == ".json":
        try:
            json.loads(content)
        except json.JSONDecodeError as exc:
            findings.append(
                {
                    "file_path": rel_path,
                    "line_start": exc.lineno,
                    "line_end": exc.lineno,
                    "severity": "Critical",
                    "source": "static",
                    "title": f"Invalid JSON: {exc.msg}",
                    "explanation": (
                        f"JSON parsing failed at line {exc.lineno}: {exc.msg}. "
                        "Invalid JSON will break configuration or package loading."
                    ),
                    "suggested_correction": "Ensure all keys/strings use double quotes and remove trailing commas.",
                    "confidence": "High",
                }
            )

    return findings


def _run_demo_ai_checks(files_map: dict[str, str]) -> list[dict]:
    """Deterministic Demo Mode review (never invents line numbers)."""
    findings: list[dict] = []
    for path, content in files_map.items():
        if "TODO" in content or "FIXME" in content:
            findings.append(
                {
                    "file_path": path,
                    "line_start": None,
                    "line_end": None,
                    "severity": "Info",
                    "source": "ai_demo",
                    "title": "Demo Review: Unresolved TODO/FIXME marker",
                    "explanation": (
                        "Demo Mode noticed a TODO or FIXME comment in this file. "
                        "Tracking and resolving these before release keeps the codebase clean."
                    ),
                    "suggested_correction": "Complete the pending item or convert it into a tracked task.",
                    "confidence": "Medium",
                }
            )
        if path.endswith((".ts", ".tsx", ".js", ".jsx")) and "console.log(" in content:
            findings.append(
                {
                    "file_path": path,
                    "line_start": None,
                    "line_end": None,
                    "severity": "Low",
                    "source": "ai_demo",
                    "title": "Demo Review: Debug console.log statement",
                    "explanation": (
                        "Demo Mode detected `console.log()` in frontend code. "
                        "Leaving debug logs in production can clutter browser devtools."
                    ),
                    "suggested_correction": "Remove `console.log()` statements or gate them behind dev mode.",
                    "confidence": "Medium",
                }
            )
    if not findings and files_map:
        first_path = next(iter(files_map))
        findings.append(
            {
                "file_path": first_path,
                "line_start": None,
                "line_end": None,
                "severity": "Info",
                "source": "ai_demo",
                "title": "Demo Review: Add unit tests and docstrings",
                "explanation": (
                    "Demo Mode did not detect static syntax errors. As a next quality step, "
                    "add unit tests and concise docstrings for public functions."
                ),
                "suggested_correction": "Add automated tests covering happy paths and edge cases.",
                "confidence": "Low",
            }
        )
    return findings


async def _call_live_ai(prompt: str) -> str:
    provider = settings.ai_provider.strip().lower()
    if provider == "ollama":
        url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": settings.ollama_model,
            "stream": False,
            "format": "json",
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
                res = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise AIProviderError("Ollama debugging request timed out", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                f"Unable to reach Ollama at {settings.ollama_base_url}",
                status_code=503,
            ) from exc
        if res.status_code != 200:
            raise AIProviderError(f"Ollama returned status {res.status_code}", status_code=502)
        try:
            return res.json()["message"]["content"]
        except (KeyError, ValueError, TypeError) as exc:
            raise AIProviderError("Invalid response from Ollama", status_code=502) from exc

    if provider == "openai_compatible":
        base = settings.ai_api_base_url.strip().rstrip("/")
        model = settings.ai_model.strip()
        if not base or not model:
            raise AIProviderError(
                "AI_API_BASE_URL and AI_MODEL must be set", status_code=503
            )
        headers = {"Content-Type": "application/json"}
        if settings.ai_api_key.strip():
            headers["Authorization"] = f"Bearer {settings.ai_api_key.strip()}"
        payload = {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
                res = await client.post(
                    f"{base}/chat/completions", headers=headers, json=payload
                )
        except httpx.TimeoutException as exc:
            raise AIProviderError("AI provider timed out", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError("Unable to reach AI provider", status_code=503) from exc
        if res.status_code != 200:
            raise AIProviderError(f"AI provider returned status {res.status_code}", status_code=502)
        try:
            return res.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise AIProviderError("Invalid response from AI provider", status_code=502) from exc

    raise AIProviderError(f"Unsupported AI_PROVIDER '{settings.ai_provider}'", status_code=503)


async def scan_workspace(
    storage: LocalWorkspaceStorage, owner_id: str, workspace_id: str
) -> tuple[str, str, bool, list[str], list[str], list[dict]]:
    """Scan supported files in an owned workspace using static checks and configured AI."""
    entries = storage.list_entries(owner_id=owner_id, workspace_id=workspace_id)
    scanned_files: list[str] = []
    skipped_files: list[str] = []
    files_map: dict[str, str] = {}
    findings: list[dict] = []

    for entry in entries:
        if entry.kind != "file":
            continue
        if is_excluded_path(entry.path):
            skipped_files.append(entry.path)
            continue
        try:
            file_obj = storage.read_file(
                owner_id=owner_id, workspace_id=workspace_id, rel_path=entry.path
            )
        except (FileNotFoundError, UnicodeDecodeError, ValueError):
            skipped_files.append(entry.path)
            continue

        scanned_files.append(entry.path)
        files_map[entry.path] = file_obj.content
        findings.extend(run_static_checks(entry.path, file_obj.content))

    provider_mode = settings.ai_provider.strip().lower() or "demo"
    if provider_mode == "demo":
        provider_label = "Demo Mode (Static AST/JSON + Template Review)"
        is_demo = True
        findings.extend(_run_demo_ai_checks(files_map))
    else:
        provider_label = (
            f"Ollama ({settings.ollama_model})"
            if provider_mode == "ollama"
            else f"OpenAI-Compatible ({settings.ai_model})"
        )
        is_demo = False
        if files_map:
            snippets = "\n\n".join(
                f"--- FILE: {p} ---\n{redact_secrets(c[:3000])}"
                for p, c in list(files_map.items())[:8]
            )
            prompt = (
                "Review these source files for bugs or improvements. Return ONLY JSON: "
                '{"findings": [{"file_path": "...", "severity": "Critical|High|Medium|Low|Info", '
                '"title": "...", "explanation": "...", "suggested_correction": "...", '
                '"confidence": "High|Medium|Low"}]}.\n\n'
                + snippets
            )
            raw = await _call_live_ai(prompt)
            try:
                parsed = _extract_json_object(raw)
                for item in parsed.get("findings", []):
                    fp = item.get("file_path")
                    if fp not in files_map:
                        continue
                    sev = item.get("severity", "Info")
                    if sev not in ("Critical", "High", "Medium", "Low", "Info"):
                        sev = "Info"
                    conf = item.get("confidence", "Medium")
                    if conf not in ("High", "Medium", "Low"):
                        conf = "Medium"
                    findings.append(
                        {
                            "file_path": fp,
                            "line_start": None,
                            "line_end": None,
                            "severity": sev,
                            "source": "ai_live",
                            "title": str(item.get("title", "AI Review Suggestion"))[:200],
                            "explanation": str(item.get("explanation", ""))[:2000],
                            "suggested_correction": str(item.get("suggested_correction", ""))[:2000],
                            "confidence": conf,
                        }
                    )
            except (ValueError, TypeError, AttributeError) as exc:
                raise AIProviderError("AI provider returned invalid findings JSON", status_code=502) from exc

    return provider_mode, provider_label, is_demo, scanned_files, skipped_files, findings


def compute_unified_diff(file_path: str, original: str, proposed: str) -> str:
    """Compute a unified diff string without modifying any file."""
    diff_lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        proposed.splitlines(keepends=True),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    )
    return "".join(diff_lines)


async def generate_fix_preview(
    finding: DebugFindingResponse, original_code: str
) -> tuple[str, str]:
    """Generate a non-destructive proposed fix and unified diff for a finding."""
    provider_mode = settings.ai_provider.strip().lower() or "demo"

    if provider_mode in ("ollama", "openai_compatible"):
        prompt = (
            "Return ONLY JSON: {\"proposed_code\": \"...\"}. "
            f"Fix this issue in `{finding.file_path}`:\n"
            f"Title: {finding.title}\n"
            f"Suggestion: {finding.suggested_correction}\n\n"
            f"Original code:\n{redact_secrets(original_code)}"
        )
        raw = await _call_live_ai(prompt)
        try:
            proposed = _extract_json_object(raw)["proposed_code"]
            if not isinstance(proposed, str) or not proposed.strip():
                raise ValueError("Empty proposed_code")
        except (KeyError, ValueError, TypeError) as exc:
            raise AIProviderError("AI provider returned invalid fix preview", status_code=502) from exc
        return proposed, compute_unified_diff(finding.file_path, original_code, proposed)

    # Deterministic / Demo fix preview
    proposed = original_code
    if "Bare except clause" in finding.title:
        proposed = re.sub(
            r"^(\s*)except\s*:",
            r"\1except Exception as exc:",
            original_code,
            flags=re.MULTILINE,
        )
    elif "console.log" in finding.title:
        proposed = re.sub(
            r"^.*console\.log\(.*\);?\r?\n?",
            "",
            original_code,
            flags=re.MULTILINE,
        )
    elif "TODO/FIXME" in finding.title:
        proposed = original_code.replace("TODO", "RESOLVED").replace("FIXME", "RESOLVED")
    else:
        # Safe illustrative comment for Demo Mode when manual edit is needed
        comment_prefix = "//" if finding.file_path.endswith((".js", ".jsx", ".ts", ".tsx", ".css")) else "#"
        proposed = (
            f"{comment_prefix} Suggested fix ({finding.title}): {finding.suggested_correction}\n"
            + original_code
        )

    return proposed, compute_unified_diff(finding.file_path, original_code, proposed)
