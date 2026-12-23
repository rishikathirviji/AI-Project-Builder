# AI Project Builder

A multi-user full-stack platform for submitting software ideas, managing projects, generating structured 17-section development plans, generating starter source code, managing isolated local workspaces, and running static + AI-assisted debugging with explicit fix approval.

## Architecture

- **Frontend (`frontend/`):** React 18, TypeScript, Vite, Tailwind CSS (light/dark adaptive theme), `@supabase/supabase-js`.
- **Backend (`backend/`):** Python FastAPI, Uvicorn, Pydantic v2, PyJWT, `httpx`.
- **Storage & Auth:**
  - **Local Development Mode (Default):** SQLite (`backend/data/ai_project_builder.db`) + local isolated workspace storage (`backend/data/workspaces`) + PBKDF2/HS256 JWT fallback.
  - **Supabase Mode (Optional / Hosted Production):** Supabase Auth (`auth.users`) + PostgreSQL schema with Row Level Security (`backend/app/db/supabase_schema.sql`).

## Features (Phases 1–8)

- **Project Management:** Create, list, view, edit, delete, search, and filter projects (`Planning`, `In Progress`, `Completed`).
- **Authentication & Isolation:** Registration, login, logout, session restoration, protected routes, and strict token-derived `owner_id` isolation.
- **AI Project Planner:** 17-section structured plans (`Demo`, `Ollama`, or `OpenAI-Compatible`), inline editing, interactive task checklist, and saved plan management.
- **AI Code Generator:** Multi-file code generation from saved plans, file preview/edit/rename/delete, explicit approval gate, and ZIP export.
- **Local Project Workspace:** Isolated per-user file/folder explorer, search, edit/save, up to 10 version snapshots per file with restore, and ZIP export.
- **AI Debugging & Analysis:** Non-executing Python `ast.parse` & JSON static checks, AI code review, diff preview, explicit Approve/Reject/Apply workflow, and automatic pre-fix snapshots.
- **Production Hardening:** Startup production config validation, `/api/health` & `/api/ready` probes, per-user AI rate limiting (`429`), request size guard (`413`), and secret-safe logging.

## Prerequisites

- Node.js 18+ and npm
- Python 3.11+

## Local Setup & Run Commands

### 1. Backend (port 8012)

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install dependencies and configure environment:

```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8012
```

### 2. Frontend (port 5173)

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173`.

## Environment Variables

See [frontend/.env.example](frontend/.env.example) and [backend/.env.example](backend/.env.example) for all variables and placeholders. Never commit `.env` files or paste real secrets into code.

- **Frontend:** `VITE_API_PROXY_TARGET`, `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`
- **Backend:** `ENVIRONMENT`, `CORS_ORIGINS`, `DATABASE_URL`, `SQLITE_DB_PATH`, `WORKSPACE_STORAGE_DIR`, `LOCAL_AUTH_SECRET`, `AUTH_TOKEN_EXPIRE_MINUTES`, `AI_RATE_LIMIT_PER_MINUTE`, `MAX_REQUEST_BODY_BYTES`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`, `SUPABASE_JWT_SECRET`, `AI_PROVIDER`, `AI_TIMEOUT_SECONDS`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `AI_API_BASE_URL`, `AI_API_KEY`, `AI_MODEL`

## Test Commands

- **Frontend typecheck & build:**
  ```bash
  cd frontend
  npm run typecheck
  npm run build
  ```
- **Backend full test suite (Phases 1–8):**
  ```bash
  cd backend
  python -m unittest discover -s tests -v
  ```

## Deployment & Free Hosting Options

- **Frontend (Static Hosting):** Ready for **Cloudflare Pages** or **Vercel** (included `frontend/vercel.json`). Build command: `npm run build`, output directory: `dist`. Set `VITE_API_BASE_URL` to your deployed backend URL.
- **Backend (Container Hosting):** Included `backend/Dockerfile` and `render.yaml` for **Render** free tier.
  - **Free-tier limitations:** Render free instances sleep after inactivity (cold-start latency), have limited RAM/CPU, and use **ephemeral local filesystems**. Local SQLite and `data/workspaces` will NOT persist across container restarts or redeploys on free ephemeral hosting.
- **Database:** For hosted multi-user production, use **Supabase PostgreSQL** (run `backend/app/db/supabase_schema.sql` in the Supabase SQL Editor) rather than local SQLite.

## Supabase PostgreSQL & Storage Setup (Phase 9)

1. **PostgreSQL Schema & RLS:** Open the Supabase **SQL Editor** and execute [backend/app/db/supabase_schema.sql](backend/app/db/supabase_schema.sql). This creates `projects`, `project_plans`, `codegen_sessions`, `workspaces`, `file_versions`, `debug_scans`, `debug_findings`, enables Row Level Security (`auth.uid() = owner_id`), and creates the private `workspaces` Storage bucket with per-user `storage.objects` policies.
2. **Backend Environment (`backend/.env`):** Set `DATABASE_URL` (Supabase Postgres connection string), `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (backend-only — never expose in `frontend/.env`), and `SUPABASE_STORAGE_BUCKET=workspaces`.
   - **JWT Verification:** Current Supabase asymmetric tokens (`ES256`/`RS256`) are verified automatically via the Supabase JWKS endpoint (`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`) without needing `SUPABASE_JWT_SECRET`. Set `SUPABASE_JWT_SECRET` only if your project still issues legacy symmetric `HS256` tokens.
3. **Database Migration & Backup:**
   - Back up your local SQLite file (`cp backend/data/ai_project_builder.db backend/data/ai_project_builder.db.bak`).
   - Run a **dry-run** first:
     ```bash
     cd backend
     python -m app.db.migrate_sqlite_to_postgres
     ```
   - Perform the migration only with explicit confirmation (`--confirm`):
     ```bash
     python -m app.db.migrate_sqlite_to_postgres --confirm
     ```
   - Source SQLite data is never deleted automatically, and `ON CONFLICT (id) DO NOTHING` prevents duplicate rows on repeated runs.

## Manual Deployment Checklist

1. Create a Supabase project, enable Email Auth, and run `backend/app/db/supabase_schema.sql`.
2. Deploy `backend/` using `backend/Dockerfile` (e.g., Render) with `ENVIRONMENT=production`, explicit `CORS_ORIGINS`, `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=workspaces` (and `SUPABASE_JWT_SECRET` only if using legacy `HS256` tokens).
3. Verify `GET https://<backend-url>/api/ready` returns `200`.
4. Deploy `frontend/` to Cloudflare Pages or Vercel with `VITE_API_BASE_URL=https://<backend-url>`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY`.
5. Test registration, login, project CRUD, planner, codegen, and debugger against the live deployment.

## Demo Mode & AI Providers

- **`AI_PROVIDER=demo` (Default):** Works out of the box with zero external API keys or paid subscriptions. Generates deterministic structured plans, starter code files, and static/AI-style debugging suggestions so the complete workflow can be explored safely.
- **`AI_PROVIDER=ollama` (Optional Local LLM):** Connects to a local Ollama server (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`).
- **`AI_PROVIDER=openai_compatible` (Optional External LLM):** Connects to any OpenAI-compatible Chat Completions endpoint (`AI_API_BASE_URL`, `AI_API_KEY`, `AI_MODEL`).

## Security Notes & Known Limitations

- Never expose `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `LOCAL_AUTH_SECRET`, or `AI_API_KEY` in `frontend/.env` (`VITE_*`).
- Generated and workspace code is never executed automatically.
- Live Supabase Auth/PostgreSQL RLS and live Ollama/OpenAI-compatible LLM inference are not tested in CI without external credentials.
- In Demo Mode, AI responses are deterministic templates rather than live LLM inference.
- Screenshots and hosted live demo links are not bundled in this repository yet.

## License

No open-source license file has been applied yet. **Recommended:** MIT License if you wish to permit broad reuse, modification, and attribution while disclaiming warranty.
