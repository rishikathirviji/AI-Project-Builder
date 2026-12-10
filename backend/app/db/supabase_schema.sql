-- Supabase PostgreSQL schema & Row Level Security (RLS) policies
-- Run this in the Supabase SQL Editor when migrating from local SQLite.

CREATE TABLE IF NOT EXISTS public.projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (char_length(trim(name)) BETWEEN 1 AND 120),
    description TEXT NOT NULL CHECK (char_length(trim(description)) BETWEEN 1 AND 4000),
    category TEXT NOT NULL CHECK (char_length(trim(category)) BETWEEN 1 AND 80),
    tech_stack JSONB NOT NULL DEFAULT '[]'::jsonb,
    status TEXT NOT NULL CHECK (status IN ('Planning', 'In Progress', 'Completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_projects_owner_id ON public.projects (owner_id);
CREATE INDEX IF NOT EXISTS idx_projects_status ON public.projects (status);

ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;

-- Users can view only their own projects
CREATE POLICY "Users can select own projects"
    ON public.projects
    FOR SELECT
    TO authenticated
    USING (auth.uid() = owner_id);

-- Users can insert projects only with their own auth.uid()
CREATE POLICY "Users can insert own projects"
    ON public.projects
    FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid() = owner_id);

-- Users can update only their own projects
CREATE POLICY "Users can update own projects"
    ON public.projects
    FOR UPDATE
    TO authenticated
    USING (auth.uid() = owner_id)
    WITH CHECK (auth.uid() = owner_id);

-- Users can delete only their own projects
CREATE POLICY "Users can delete own projects"
    ON public.projects
    FOR DELETE
    TO authenticated
    USING (auth.uid() = owner_id);

-- Saved AI Project Plans
CREATE TABLE IF NOT EXISTS public.project_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    project_id UUID REFERENCES public.projects(id) ON DELETE SET NULL,
    idea TEXT NOT NULL,
    description TEXT NOT NULL,
    complexity TEXT NOT NULL CHECK (complexity IN ('Beginner', 'Intermediate', 'Advanced')),
    provider_mode TEXT NOT NULL,
    is_demo BOOLEAN NOT NULL DEFAULT FALSE,
    plan_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_project_plans_owner_id ON public.project_plans (owner_id);
CREATE INDEX IF NOT EXISTS idx_project_plans_project_id ON public.project_plans (project_id);

ALTER TABLE public.project_plans ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can select own plans"
    ON public.project_plans FOR SELECT TO authenticated
    USING (auth.uid() = owner_id);

CREATE POLICY "Users can insert own plans"
    ON public.project_plans FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can update own plans"
    ON public.project_plans FOR UPDATE TO authenticated
    USING (auth.uid() = owner_id)
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can delete own plans"
    ON public.project_plans FOR DELETE TO authenticated
    USING (auth.uid() = owner_id);

-- Code Generation Sessions
CREATE TABLE IF NOT EXISTS public.codegen_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    plan_id UUID NOT NULL REFERENCES public.project_plans(id) ON DELETE CASCADE,
    target_scope TEXT NOT NULL,
    tech_stack_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    provider_mode TEXT NOT NULL,
    provider_label TEXT NOT NULL,
    is_demo BOOLEAN NOT NULL DEFAULT FALSE,
    is_approved BOOLEAN NOT NULL DEFAULT FALSE,
    files_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_codegen_owner_id ON public.codegen_sessions (owner_id);
CREATE INDEX IF NOT EXISTS idx_codegen_plan_id ON public.codegen_sessions (plan_id);

ALTER TABLE public.codegen_sessions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can select own codegen sessions"
    ON public.codegen_sessions FOR SELECT TO authenticated
    USING (auth.uid() = owner_id);

CREATE POLICY "Users can insert own codegen sessions"
    ON public.codegen_sessions FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can update own codegen sessions"
    ON public.codegen_sessions FOR UPDATE TO authenticated
    USING (auth.uid() = owner_id)
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can delete own codegen sessions"
    ON public.codegen_sessions FOR DELETE TO authenticated
    USING (auth.uid() = owner_id);

-- Local/Cloud Workspaces
CREATE TABLE IF NOT EXISTS public.workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    session_id UUID NOT NULL REFERENCES public.codegen_sessions(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_workspaces_owner_id ON public.workspaces (owner_id);
CREATE INDEX IF NOT EXISTS idx_workspaces_session_id ON public.workspaces (session_id);

ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can select own workspaces"
    ON public.workspaces FOR SELECT TO authenticated
    USING (auth.uid() = owner_id);

CREATE POLICY "Users can insert own workspaces"
    ON public.workspaces FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can update own workspaces"
    ON public.workspaces FOR UPDATE TO authenticated
    USING (auth.uid() = owner_id)
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can delete own workspaces"
    ON public.workspaces FOR DELETE TO authenticated
    USING (auth.uid() = owner_id);

-- Workspace File Version History
CREATE TABLE IF NOT EXISTS public.file_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    content TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_file_versions_lookup
    ON public.file_versions (workspace_id, owner_id, file_path);

ALTER TABLE public.file_versions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can select own file versions"
    ON public.file_versions FOR SELECT TO authenticated
    USING (auth.uid() = owner_id);

CREATE POLICY "Users can insert own file versions"
    ON public.file_versions FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can delete own file versions"
    ON public.file_versions FOR DELETE TO authenticated
    USING (auth.uid() = owner_id);

-- AI Debugging Scans
CREATE TABLE IF NOT EXISTS public.debug_scans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    provider_mode TEXT NOT NULL,
    provider_label TEXT NOT NULL,
    is_demo BOOLEAN NOT NULL DEFAULT FALSE,
    scanned_files_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    skipped_files_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_debug_scans_owner
    ON public.debug_scans (owner_id, workspace_id);

ALTER TABLE public.debug_scans ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can select own debug scans"
    ON public.debug_scans FOR SELECT TO authenticated
    USING (auth.uid() = owner_id);

CREATE POLICY "Users can insert own debug scans"
    ON public.debug_scans FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can delete own debug scans"
    ON public.debug_scans FOR DELETE TO authenticated
    USING (auth.uid() = owner_id);

-- AI Debugging Findings & Fix Proposals
CREATE TABLE IF NOT EXISTS public.debug_findings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_id UUID NOT NULL REFERENCES public.debug_scans(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    line_start INTEGER,
    line_end INTEGER,
    severity TEXT NOT NULL CHECK (severity IN ('Critical', 'High', 'Medium', 'Low', 'Info')),
    source TEXT NOT NULL CHECK (source IN ('static', 'ai_demo', 'ai_live')),
    title TEXT NOT NULL,
    explanation TEXT NOT NULL,
    suggested_correction TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('High', 'Medium', 'Low')),
    fix_status TEXT NOT NULL DEFAULT 'pending' CHECK (fix_status IN ('pending', 'approved', 'rejected', 'applied')),
    original_code TEXT,
    proposed_code TEXT,
    diff_text TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_debug_findings_scan
    ON public.debug_findings (scan_id, owner_id);

ALTER TABLE public.debug_findings ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can select own debug findings"
    ON public.debug_findings FOR SELECT TO authenticated
    USING (auth.uid() = owner_id);

CREATE POLICY "Users can insert own debug findings"
    ON public.debug_findings FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can update own debug findings"
    ON public.debug_findings FOR UPDATE TO authenticated
    USING (auth.uid() = owner_id)
    WITH CHECK (auth.uid() = owner_id);

CREATE POLICY "Users can delete own debug findings"
    ON public.debug_findings FOR DELETE TO authenticated
    USING (auth.uid() = owner_id);

-- Private Supabase Storage Bucket & Policies for Workspaces
INSERT INTO storage.buckets (id, name, public)
VALUES ('workspaces', 'workspaces', FALSE)
ON CONFLICT (id) DO NOTHING;

CREATE POLICY "Users can read own workspace objects"
    ON storage.objects FOR SELECT TO authenticated
    USING (
        bucket_id = 'workspaces'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Users can upload own workspace objects"
    ON storage.objects FOR INSERT TO authenticated
    WITH CHECK (
        bucket_id = 'workspaces'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Users can update own workspace objects"
    ON storage.objects FOR UPDATE TO authenticated
    USING (
        bucket_id = 'workspaces'
        AND (storage.foldername(name))[1] = auth.uid()::text
    )
    WITH CHECK (
        bucket_id = 'workspaces'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Users can delete own workspace objects"
    ON storage.objects FOR DELETE TO authenticated
    USING (
        bucket_id = 'workspaces'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );
