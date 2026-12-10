import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  approveCodeGenSession,
  deleteCodeGenSession,
  deleteGeneratedFile,
  downloadApprovedZip,
  generateCode,
  listCodeGenSessions,
  updateGeneratedFile,
} from '../api/codegen';
import { listPlans } from '../api/plans';
import { UnauthorizedError } from '../api/projects';
import { importCodeGenToWorkspace } from '../api/workspaces';
import type { CodeGenSession } from '../types/codegen';
import type { SavedPlan } from '../types/plan';

interface CodeGenViewProps {
  token: string;
  onUnauthorized: () => Promise<void>;
  onImportedWorkspace?: (workspaceId: string) => void;
}

export function CodeGenView({
  token,
  onUnauthorized,
  onImportedWorkspace,
}: CodeGenViewProps) {
  const [plans, setPlans] = useState<SavedPlan[]>([]);
  const [sessions, setSessions] = useState<CodeGenSession[]>([]);
  const [loadingInit, setLoadingInit] = useState(true);

  const [selectedPlanId, setSelectedPlanId] = useState('');
  const [targetScope, setTargetScope] = useState('');
  const [techStackInput, setTechStackInput] = useState('');

  const [generating, setGenerating] = useState(false);
  const [savingFile, setSavingFile] = useState(false);
  const [approving, setApproving] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [importing, setImporting] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [activeSession, setActiveSession] = useState<CodeGenSession | null>(
    null
  );
  const [selectedFilePath, setSelectedFilePath] = useState<string>('');
  const [editorContent, setEditorContent] = useState<string>('');
  const [renameInput, setRenameInput] = useState<string>('');

  const selectedPlan = useMemo(
    () => plans.find((p) => p.id === selectedPlanId) ?? null,
    [plans, selectedPlanId]
  );

  const scopeOptions = useMemo(() => {
    if (!selectedPlan) return [];
    return [
      ...selectedPlan.plan.development_milestones.map((m) => m.title),
      ...selectedPlan.plan.core_features,
    ];
  }, [selectedPlan]);

  const loadData = useCallback(
    async (signal?: AbortSignal) => {
      setLoadingInit(true);
      try {
        const [loadedPlans, loadedSessions] = await Promise.all([
          listPlans(token, undefined, signal),
          listCodeGenSessions(token, undefined, signal),
        ]);
        setPlans(loadedPlans);
        setSessions(loadedSessions);

        if (loadedPlans.length > 0 && !selectedPlanId) {
          const first = loadedPlans[0];
          setSelectedPlanId(first.id);
          setTargetScope(
            first.plan.development_milestones[0]?.title ??
              first.plan.core_features[0] ??
              'Core Foundation'
          );
          setTechStackInput(first.plan.recommended_tech_stack.join(', '));
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof UnauthorizedError) {
          await onUnauthorized();
          return;
        }
        setError(
          err instanceof Error ? err.message : 'Failed to load plans or sessions'
        );
      } finally {
        setLoadingInit(false);
      }
    },
    [token, selectedPlanId, onUnauthorized]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  const selectFile = (session: CodeGenSession, path: string) => {
    const match = session.files.find((f) => f.path === path) ?? session.files[0];
    if (!match) return;
    setSelectedFilePath(match.path);
    setEditorContent(match.content);
    setRenameInput(match.path);
  };

  const handlePlanChange = (planId: string) => {
    setSelectedPlanId(planId);
    const plan = plans.find((p) => p.id === planId);
    if (plan) {
      setTargetScope(
        plan.plan.development_milestones[0]?.title ??
          plan.plan.core_features[0] ??
          'Core Foundation'
      );
      setTechStackInput(plan.plan.recommended_tech_stack.join(', '));
    }
  };

  const handleGenerate = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    if (!selectedPlanId) {
      setError('Select a saved project plan first.');
      return;
    }

    const techStack = techStackInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    if (techStack.length === 0) {
      setError('Enter at least one technology in the stack.');
      return;
    }

    setGenerating(true);
    try {
      const session = await generateCode(token, {
        plan_id: selectedPlanId,
        target_scope: targetScope.trim(),
        tech_stack: techStack,
      });
      setActiveSession(session);
      setSessions((prev) => [session, ...prev]);
      if (session.files.length > 0) {
        selectFile(session, session.files[0].path);
      }
      setNotice('Code generation session created.');
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to generate code'
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveFile = async () => {
    if (!activeSession || !selectedFilePath) return;
    setSavingFile(true);
    setError(null);
    setNotice(null);
    try {
      const trimmedNewPath = renameInput.trim();
      const updated = await updateGeneratedFile(
        token,
        activeSession.id,
        selectedFilePath,
        {
          content: editorContent,
          ...(trimmedNewPath && trimmedNewPath !== selectedFilePath
            ? { new_path: trimmedNewPath }
            : {}),
        }
      );
      setActiveSession(updated);
      setSessions((prev) =>
        prev.map((s) => (s.id === updated.id ? updated : s))
      );
      const nextPath =
        trimmedNewPath && trimmedNewPath !== selectedFilePath
          ? trimmedNewPath
          : selectedFilePath;
      selectFile(updated, nextPath);
      setNotice('File saved.');
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to save file');
    } finally {
      setSavingFile(false);
    }
  };

  const handleDeleteFile = async (path: string) => {
    if (!activeSession) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await deleteGeneratedFile(token, activeSession.id, path);
      setActiveSession(updated);
      setSessions((prev) =>
        prev.map((s) => (s.id === updated.id ? updated : s))
      );
      if (selectedFilePath === path && updated.files.length > 0) {
        selectFile(updated, updated.files[0].path);
      }
      setNotice(`Deleted ${path}.`);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to delete file');
    }
  };

  const handleApprove = async () => {
    if (!activeSession) return;
    setApproving(true);
    setError(null);
    setNotice(null);
    try {
      const approved = await approveCodeGenSession(token, activeSession.id);
      setActiveSession(approved);
      setSessions((prev) =>
        prev.map((s) => (s.id === approved.id ? approved : s))
      );
      setNotice('Output approved. ZIP export is now enabled.');
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to approve session');
    } finally {
      setApproving(false);
    }
  };

  const handleDownloadZip = async () => {
    if (!activeSession) return;
    setDownloading(true);
    setError(null);
    try {
      const blob = await downloadApprovedZip(token, activeSession.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `ai-project-${activeSession.id.split('-')[0]}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to download ZIP');
    } finally {
      setDownloading(false);
    }
  };

  const handleImportWorkspace = async () => {
    if (!activeSession) return;
    setImporting(true);
    setError(null);
    try {
      const ws = await importCodeGenToWorkspace(token, activeSession.id);
      if (onImportedWorkspace) {
        onImportedWorkspace(ws.id);
      } else {
        setNotice(`Imported into workspace "${ws.name}".`);
      }
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to import to workspace'
      );
    } finally {
      setImporting(false);
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    try {
      await deleteCodeGenSession(token, sessionId);
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
      if (activeSession?.id === sessionId) {
        setActiveSession(null);
        setSelectedFilePath('');
        setEditorContent('');
      }
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to delete session'
      );
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
          AI Code Generator
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Convert a saved project plan into an organized, editable, and
          downloadable source-code archive.
        </p>
      </div>

      {loadingInit ? (
        <p className="text-sm text-slate-500">Loading saved plans...</p>
      ) : plans.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center dark:border-slate-800 dark:bg-slate-900/60">
          <h2 className="text-lg font-semibold">No saved plans found</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Create and save a project plan in the AI Planner first, then return
            here to generate source code.
          </p>
        </div>
      ) : (
        <form
          onSubmit={(e) => void handleGenerate(e)}
          className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/80"
        >
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <label
                htmlFor="codegen-plan"
                className="block text-sm font-medium text-slate-700 dark:text-slate-300"
              >
                Saved Project Plan
              </label>
              <select
                id="codegen-plan"
                value={selectedPlanId}
                onChange={(e) => handlePlanChange(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              >
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.idea} ({p.complexity})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="codegen-scope"
                className="block text-sm font-medium text-slate-700 dark:text-slate-300"
              >
                Milestone or Feature
              </label>
              <select
                id="codegen-scope"
                value={targetScope}
                onChange={(e) => setTargetScope(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              >
                {scopeOptions.map((opt, idx) => (
                  <option key={`${opt}-${idx}`} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label
              htmlFor="codegen-stack"
              className="block text-sm font-medium text-slate-700 dark:text-slate-300"
            >
              Technology Stack (comma-separated)
            </label>
            <input
              id="codegen-stack"
              type="text"
              required
              value={techStackInput}
              onChange={(e) => setTechStackInput(e.target.value)}
              placeholder="React, TypeScript, FastAPI, SQLite"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            />
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-700 dark:text-rose-300"
            >
              {error}
            </div>
          )}

          {notice && (
            <div
              role="status"
              className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300"
            >
              {notice}
            </div>
          )}

          <button
            type="submit"
            disabled={generating}
            className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {generating ? 'Generating Code...' : 'Generate Code'}
          </button>
        </form>
      )}

      {activeSession && (
        <div className="space-y-4">
          {activeSession.is_demo && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-800 dark:text-amber-300">
              <strong>Demo Mode:</strong> {activeSession.provider_label}. Files
              are starter templates; review before use.
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900/80">
            <div className="text-sm">
              <span className="font-semibold">{activeSession.target_scope}</span>
              <span className="ml-2 text-xs text-slate-500 dark:text-slate-400">
                ({activeSession.files.length} files ·{' '}
                {activeSession.is_approved ? 'Approved' : 'Pending Approval'})
              </span>
            </div>
            <div className="flex items-center gap-2">
              {!activeSession.is_approved && (
                <button
                  type="button"
                  disabled={approving}
                  onClick={() => void handleApprove()}
                  className="rounded-lg bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  {approving ? 'Approving...' : 'Approve Output'}
                </button>
              )}
              <button
                type="button"
                disabled={!activeSession.is_approved || downloading}
                onClick={() => void handleDownloadZip()}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {downloading ? 'Preparing ZIP...' : 'Download ZIP'}
              </button>
              <button
                type="button"
                disabled={!activeSession.is_approved || importing}
                onClick={() => void handleImportWorkspace()}
                className="rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-4 py-1.5 text-sm font-semibold text-indigo-700 hover:bg-indigo-500/20 disabled:cursor-not-allowed disabled:opacity-40 dark:text-indigo-300"
              >
                {importing ? 'Importing...' : 'Import to Workspace'}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <aside className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                File Explorer
              </h2>
              <ul className="mt-3 space-y-1">
                {activeSession.files.map((file) => {
                  const selected = file.path === selectedFilePath;
                  return (
                    <li
                      key={file.path}
                      className={`flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs ${
                        selected
                          ? 'bg-indigo-50 font-semibold text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300'
                          : 'text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => selectFile(activeSession, file.path)}
                        className="flex-1 truncate text-left font-mono"
                      >
                        {file.path}
                      </button>
                      {activeSession.files.length > 1 && (
                        <button
                          type="button"
                          onClick={() => void handleDeleteFile(file.path)}
                          className="text-rose-600 hover:text-rose-500 dark:text-rose-400"
                          aria-label={`Delete ${file.path}`}
                        >
                          ✕
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </aside>

            <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80 lg:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  type="text"
                  aria-label="File path"
                  value={renameInput}
                  onChange={(e) => setRenameInput(e.target.value)}
                  className="flex-1 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 font-mono text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                />
                <button
                  type="button"
                  disabled={savingFile}
                  onClick={() => void handleSaveFile()}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                >
                  {savingFile ? 'Saving...' : 'Save File'}
                </button>
              </div>

              <textarea
                aria-label="Code editor"
                rows={18}
                value={editorContent}
                onChange={(e) => setEditorContent(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-slate-50 p-3 font-mono text-xs leading-relaxed text-slate-900 focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              />
            </section>
          </div>
        </div>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/80">
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
          Generation Sessions
        </h2>
        {sessions.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
            No code generation sessions yet.
          </p>
        ) : (
          <div className="mt-3 space-y-2">
            {sessions.map((s) => (
              <div
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-3 dark:border-slate-800"
              >
                <div>
                  <p className="text-sm font-semibold">{s.target_scope}</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {s.files.length} files ·{' '}
                    {s.is_approved ? 'Approved' : 'Unapproved'} ·{' '}
                    {s.is_demo ? 'Demo Mode' : s.provider_mode}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setActiveSession(s);
                      if (s.files.length > 0) selectFile(s, s.files[0].path);
                    }}
                    className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                  >
                    Open
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteSession(s.id)}
                    className="rounded-lg border border-rose-500/30 px-3 py-1 text-xs font-medium text-rose-600 hover:bg-rose-500/10 dark:text-rose-400"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
