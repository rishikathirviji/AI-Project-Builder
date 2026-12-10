import { useCallback, useEffect, useRef, useState } from 'react';
import { UnauthorizedError } from '../api/projects';
import {
  createWorkspaceFile,
  createWorkspaceFolder,
  deleteWorkspace,
  deleteWorkspaceEntry,
  downloadWorkspaceZip,
  listFileVersions,
  listWorkspaceEntries,
  listWorkspaces,
  readWorkspaceFile,
  renameWorkspaceEntry,
  restoreFileVersion,
  updateWorkspaceFile,
} from '../api/workspaces';
import { ConfirmDialog } from './ConfirmDialog';
import type {
  FileVersion,
  Workspace,
  WorkspaceEntry,
  WorkspaceFile,
} from '../types/workspace';

interface WorkspaceViewProps {
  token: string;
  initialWorkspaceId?: string | null;
  onUnauthorized: () => Promise<void>;
}

export function WorkspaceView({
  token,
  initialWorkspaceId,
  onUnauthorized,
}: WorkspaceViewProps) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [selectedWs, setSelectedWs] = useState<Workspace | null>(null);

  const [entries, setEntries] = useState<WorkspaceEntry[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState('');
  const [loadingEntries, setLoadingEntries] = useState(false);

  const [activeFile, setActiveFile] = useState<WorkspaceFile | null>(null);
  const [editorContent, setEditorContent] = useState('');
  const [saveStatus, setSaveStatus] = useState<'saved' | 'dirty' | 'saving'>(
    'saved'
  );
  const [versions, setVersions] = useState<FileVersion[]>([]);

  const [newPathInput, setNewPathInput] = useState('');
  const [creatingEntry, setCreatingEntry] = useState(false);
  const newPathInputRef = useRef<HTMLInputElement>(null);
  const [renameTarget, setRenameTarget] = useState<string>('');
  const [renameNewPath, setRenameNewPath] = useState<string>('');

  const [error, setError] = useState<string | null>(null);
  const [deletingWs, setDeletingWs] = useState<Workspace | null>(null);
  const [deletingSubmitting, setDeletingSubmitting] = useState(false);

  const [restoringVersion, setRestoringVersion] = useState<FileVersion | null>(
    null
  );
  const [restoringSubmitting, setRestoringSubmitting] = useState(false);

  const loadWorkspaces = useCallback(
    async (signal?: AbortSignal) => {
      setLoadingList(true);
      setError(null);
      try {
        const list = await listWorkspaces(token, signal);
        setWorkspaces(list);
        if (initialWorkspaceId) {
          const match = list.find((w) => w.id === initialWorkspaceId);
          if (match) setSelectedWs(match);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof UnauthorizedError) {
          await onUnauthorized();
          return;
        }
        setError(
          err instanceof Error ? err.message : 'Failed to load workspaces'
        );
      } finally {
        setLoadingList(false);
      }
    },
    [token, initialWorkspaceId, onUnauthorized]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadWorkspaces(controller.signal);
    return () => controller.abort();
  }, [loadWorkspaces]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearchQuery(searchQuery);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const loadEntries = useCallback(
    async (wsId: string, signal?: AbortSignal) => {
      setLoadingEntries(true);
      try {
        const list = await listWorkspaceEntries(
          token,
          wsId,
          debouncedSearchQuery,
          signal
        );
        setEntries(list);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof UnauthorizedError) {
          await onUnauthorized();
          return;
        }
        setError(
          err instanceof Error ? err.message : 'Failed to load workspace files'
        );
      } finally {
        setLoadingEntries(false);
      }
    },
    [token, debouncedSearchQuery, onUnauthorized]
  );

  useEffect(() => {
    if (!selectedWs) {
      setEntries([]);
      setActiveFile(null);
      setVersions([]);
      return;
    }
    const controller = new AbortController();
    void loadEntries(selectedWs.id, controller.signal);
    return () => controller.abort();
  }, [selectedWs, loadEntries]);

  const openFile = async (path: string) => {
    if (!selectedWs) return;
    setError(null);
    try {
      const [fileData, fileVersions] = await Promise.all([
        readWorkspaceFile(token, selectedWs.id, path),
        listFileVersions(token, selectedWs.id, path),
      ]);
      setActiveFile(fileData);
      setEditorContent(fileData.content);
      setSaveStatus('saved');
      setVersions(fileVersions);
      setRenameTarget(fileData.path);
      setRenameNewPath(fileData.path);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to open file');
    }
  };

  const handleSaveFile = async () => {
    if (!selectedWs || !activeFile) return;
    setSaveStatus('saving');
    setError(null);
    try {
      const updated = await updateWorkspaceFile(
        token,
        selectedWs.id,
        activeFile.path,
        editorContent
      );
      setActiveFile(updated);
      setSaveStatus('saved');
      const updatedVersions = await listFileVersions(
        token,
        selectedWs.id,
        updated.path
      );
      setVersions(updatedVersions);
      await loadEntries(selectedWs.id);
    } catch (err) {
      setSaveStatus('dirty');
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to save file');
    }
  };

  const handleCreateFile = async () => {
    if (!selectedWs) return;
    const trimmed = newPathInput.trim();
    if (!trimmed) {
      setError('Enter a file path (e.g. src/utils.ts) before clicking + File.');
      newPathInputRef.current?.focus();
      return;
    }
    setError(null);
    setCreatingEntry(true);
    try {
      const created = await createWorkspaceFile(
        token,
        selectedWs.id,
        trimmed,
        ''
      );
      setNewPathInput('');
      setSearchQuery('');
      setDebouncedSearchQuery('');
      await loadEntries(selectedWs.id);
      await openFile(created.path);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to create file');
    } finally {
      setCreatingEntry(false);
    }
  };

  const handleCreateFolder = async () => {
    if (!selectedWs) return;
    const trimmed = newPathInput.trim();
    if (!trimmed) {
      setError('Enter a folder path (e.g. docs or src/utils) before clicking + Folder.');
      newPathInputRef.current?.focus();
      return;
    }
    setError(null);
    setCreatingEntry(true);
    try {
      await createWorkspaceFolder(token, selectedWs.id, trimmed);
      setNewPathInput('');
      setSearchQuery('');
      setDebouncedSearchQuery('');
      await loadEntries(selectedWs.id);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to create folder');
    } finally {
      setCreatingEntry(false);
    }
  };

  const handleRename = async () => {
    if (!selectedWs || !renameTarget || !renameNewPath.trim()) return;
    if (renameTarget === renameNewPath.trim()) return;
    setError(null);
    try {
      const res = await renameWorkspaceEntry(
        token,
        selectedWs.id,
        renameTarget,
        renameNewPath.trim()
      );
      await loadEntries(selectedWs.id);
      if (activeFile?.path === renameTarget) {
        await openFile(res.new_path);
      }
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to rename entry');
    }
  };

  const handleDeleteEntry = async (path: string) => {
    if (!selectedWs) return;
    setError(null);
    try {
      await deleteWorkspaceEntry(token, selectedWs.id, path);
      if (activeFile?.path === path) {
        setActiveFile(null);
        setEditorContent('');
        setVersions([]);
      }
      await loadEntries(selectedWs.id);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to delete entry');
    }
  };

  const handleRestoreVersion = async () => {
    if (!selectedWs || !restoringVersion) return;
    setRestoringSubmitting(true);
    setError(null);
    try {
      const restored = await restoreFileVersion(
        token,
        selectedWs.id,
        restoringVersion.id
      );
      setActiveFile(restored);
      setEditorContent(restored.content);
      setSaveStatus('saved');
      const updatedVersions = await listFileVersions(
        token,
        selectedWs.id,
        restored.path
      );
      setVersions(updatedVersions);
      setRestoringVersion(null);
      await loadEntries(selectedWs.id);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to restore version');
    } finally {
      setRestoringSubmitting(false);
    }
  };

  const handleExportZip = async () => {
    if (!selectedWs) return;
    setError(null);
    try {
      const blob = await downloadWorkspaceZip(token, selectedWs.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `workspace-${selectedWs.id.split('-')[0]}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to export ZIP');
    }
  };

  const handleConfirmDeleteWorkspace = async () => {
    if (!deletingWs) return;
    setDeletingSubmitting(true);
    try {
      await deleteWorkspace(token, deletingWs.id);
      setWorkspaces((prev) => prev.filter((w) => w.id !== deletingWs.id));
      if (selectedWs?.id === deletingWs.id) {
        setSelectedWs(null);
      }
      setDeletingWs(null);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to delete workspace'
      );
    } finally {
      setDeletingSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
            Local Project Workspaces
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Browse, edit, version-track, and export approved generated projects
            in isolated storage.
          </p>
        </div>

        {selectedWs && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSelectedWs(null)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
            >
              All Workspaces
            </button>
            <button
              type="button"
              onClick={() => void handleExportZip()}
              className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-500"
            >
              Export ZIP
            </button>
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300"
        >
          {error}
        </div>
      )}

      {!selectedWs ? (
        loadingList ? (
          <p className="text-sm text-slate-500">Loading workspaces...</p>
        ) : workspaces.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center dark:border-slate-800 dark:bg-slate-900/60">
            <h2 className="text-lg font-semibold">No workspaces yet</h2>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
              Approve a code generation session in the Code Generator and click
              Import to Workspace.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {workspaces.map((ws) => (
              <article
                key={ws.id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900/80"
              >
                <div>
                  <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                    {ws.name}
                  </h2>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    {ws.file_count} files · {(ws.total_bytes / 1024).toFixed(1)}{' '}
                    KB
                  </p>
                  <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                    Updated {new Date(ws.updated_at).toLocaleString()}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 dark:border-slate-800">
                  <button
                    type="button"
                    onClick={() => setSelectedWs(ws)}
                    className="text-sm font-semibold text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
                  >
                    Open Workspace
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeletingWs(ws)}
                    className="text-sm font-medium text-rose-600 hover:text-rose-500 dark:text-rose-400"
                  >
                    Delete
                  </button>
                </div>
              </article>
            ))}
          </div>
        )
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <aside className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                {selectedWs.name}
              </h2>
              <input
                type="search"
                aria-label="Search workspace files"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search files by name..."
                className="mt-2 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              />
            </div>

            <div className="space-y-2 border-b border-slate-200 pb-3 dark:border-slate-800">
              <input
                ref={newPathInputRef}
                type="text"
                aria-label="New file or folder path"
                value={newPathInput}
                onChange={(e) => setNewPathInput(e.target.value)}
                placeholder="e.g. src/utils.ts or docs"
                className="w-full rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 font-mono text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              />
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={creatingEntry}
                  onClick={() => void handleCreateFile()}
                  className="flex-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:hover:bg-slate-800"
                >
                  {creatingEntry ? 'Creating...' : '+ File'}
                </button>
                <button
                  type="button"
                  disabled={creatingEntry}
                  onClick={() => void handleCreateFolder()}
                  className="flex-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:hover:bg-slate-800"
                >
                  {creatingEntry ? 'Creating...' : '+ Folder'}
                </button>
              </div>
            </div>

            {loadingEntries ? (
              <p className="text-xs text-slate-500">Loading files...</p>
            ) : entries.length === 0 ? (
              <p className="text-xs text-slate-500">No matching entries.</p>
            ) : (
              <ul className="max-h-96 space-y-1 overflow-y-auto">
                {entries.map((entry) => {
                  const isActive = activeFile?.path === entry.path;
                  return (
                    <li
                      key={entry.path}
                      className={`flex items-center justify-between gap-2 rounded-lg px-2 py-1 text-xs ${
                        isActive
                          ? 'bg-indigo-50 font-semibold text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300'
                          : 'text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
                      }`}
                    >
                      {entry.kind === 'folder' ? (
                        <span className="flex-1 truncate font-mono text-slate-500 dark:text-slate-400">
                          [{entry.path}]
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void openFile(entry.path)}
                          className="flex-1 truncate text-left font-mono"
                        >
                          {entry.path}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void handleDeleteEntry(entry.path)}
                        className="text-rose-600 hover:text-rose-500 dark:text-rose-400"
                        aria-label={`Delete ${entry.path}`}
                      >
                        ✕
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </aside>

          <section className="space-y-4 lg:col-span-2">
            {!activeFile ? (
              <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                Select a file from the explorer to preview, edit, or inspect
                version history.
              </div>
            ) : (
              <>
                <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-1 items-center gap-2">
                      <input
                        type="text"
                        aria-label="Rename file path"
                        value={renameNewPath}
                        onChange={(e) => setRenameNewPath(e.target.value)}
                        className="flex-1 rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1 font-mono text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                      />
                      <button
                        type="button"
                        onClick={() => void handleRename()}
                        className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                      >
                        Rename
                      </button>
                    </div>

                    <div className="flex items-center gap-3">
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        {saveStatus === 'saving'
                          ? 'Saving...'
                          : saveStatus === 'dirty'
                            ? 'Unsaved changes'
                            : 'Saved'}
                      </span>
                      <button
                        type="button"
                        disabled={saveStatus === 'saving'}
                        onClick={() => void handleSaveFile()}
                        className="rounded-lg bg-emerald-600 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                      >
                        Save File
                      </button>
                    </div>
                  </div>

                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Last modified:{' '}
                    {new Date(activeFile.modified_at).toLocaleString()} ·{' '}
                    {activeFile.size_bytes} bytes
                  </p>

                  <textarea
                    aria-label="Workspace file editor"
                    rows={16}
                    value={editorContent}
                    onChange={(e) => {
                      setEditorContent(e.target.value);
                      setSaveStatus('dirty');
                    }}
                    className="w-full rounded-lg border border-slate-300 bg-slate-50 p-3 font-mono text-xs leading-relaxed text-slate-900 focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Version History ({versions.length})
                  </h3>
                  {versions.length === 0 ? (
                    <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                      No previous versions yet. A snapshot is saved
                      automatically each time you modify this file.
                    </p>
                  ) : (
                    <ul className="mt-3 space-y-1.5">
                      {versions.map((ver) => (
                        <li
                          key={ver.id}
                          className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-1.5 text-xs dark:border-slate-800"
                        >
                          <span className="text-slate-600 dark:text-slate-300">
                            {new Date(ver.created_at).toLocaleString()} (
                            {ver.size_bytes} bytes)
                          </span>
                          <button
                            type="button"
                            onClick={() => setRestoringVersion(ver)}
                            className="font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
                          >
                            Restore
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      )}

      {deletingWs && (
        <ConfirmDialog
          title="Delete Workspace"
          message={`Are you sure you want to delete "${deletingWs.name}" and all its files? This cannot be undone.`}
          confirming={deletingSubmitting}
          onConfirm={handleConfirmDeleteWorkspace}
          onCancel={() => setDeletingWs(null)}
        />
      )}

      {restoringVersion && (
        <ConfirmDialog
          title="Restore File Version"
          message={`Restore "${restoringVersion.file_path}" to the snapshot from ${new Date(restoringVersion.created_at).toLocaleString()}? Your current content will be saved as a new snapshot first.`}
          confirmLabel="Restore"
          confirming={restoringSubmitting}
          onConfirm={handleRestoreVersion}
          onCancel={() => setRestoringVersion(null)}
        />
      )}
    </div>
  );
}
