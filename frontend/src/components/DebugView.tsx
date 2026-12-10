import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  applyFindingFix,
  decideFindingFix,
  generateFindingFix,
  listDebugScans,
  startDebugScan,
} from '../api/debug';
import { UnauthorizedError } from '../api/projects';
import {
  listFileVersions,
  listWorkspaces,
  restoreFileVersion,
} from '../api/workspaces';
import { ConfirmDialog } from './ConfirmDialog';
import {
  ISSUE_SEVERITIES,
  type DebugFinding,
  type DebugScan,
  type IssueSeverity,
} from '../types/debug';
import type { FileVersion, Workspace } from '../types/workspace';

interface DebugViewProps {
  token: string;
  onUnauthorized: () => Promise<void>;
}

const SEVERITY_BADGE: Record<IssueSeverity, string> = {
  Critical:
    'bg-rose-500/15 text-rose-700 dark:text-rose-300 ring-rose-500/30',
  High: 'bg-orange-500/15 text-orange-700 dark:text-orange-300 ring-orange-500/30',
  Medium:
    'bg-amber-500/15 text-amber-700 dark:text-amber-300 ring-amber-500/30',
  Low: 'bg-sky-500/15 text-sky-700 dark:text-sky-300 ring-sky-500/30',
  Info: 'bg-slate-500/15 text-slate-700 dark:text-slate-300 ring-slate-500/30',
};

export function DebugView({ token, onUnauthorized }: DebugViewProps) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedWsId, setSelectedWsId] = useState('');
  const [loadingInit, setLoadingInit] = useState(true);

  const [scanning, setScanning] = useState(false);
  const [scanHistory, setScanHistory] = useState<DebugScan[]>([]);
  const [activeScan, setActiveScan] = useState<DebugScan | null>(null);

  const [severityFilter, setSeverityFilter] = useState<IssueSeverity | 'All'>(
    'All'
  );
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(
    null
  );

  const [generatingFix, setGeneratingFix] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [applying, setApplying] = useState(false);

  const [versions, setVersions] = useState<FileVersion[]>([]);
  const [restoringVersion, setRestoringVersion] = useState<FileVersion | null>(
    null
  );
  const [restoringSubmitting, setRestoringSubmitting] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadWorkspaces = useCallback(
    async (signal?: AbortSignal) => {
      setLoadingInit(true);
      try {
        const list = await listWorkspaces(token, signal);
        setWorkspaces(list);
        if (list.length > 0 && !selectedWsId) {
          setSelectedWsId(list[0].id);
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
        setLoadingInit(false);
      }
    },
    [token, selectedWsId, onUnauthorized]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadWorkspaces(controller.signal);
    return () => controller.abort();
  }, [loadWorkspaces]);

  const loadHistory = useCallback(
    async (wsId: string, signal?: AbortSignal) => {
      if (!wsId) return;
      try {
        const scans = await listDebugScans(token, wsId, signal);
        setScanHistory(scans);
        if (scans.length > 0) {
          setActiveScan(scans[0]);
          setSelectedFindingId(scans[0].findings[0]?.id ?? null);
        } else {
          setActiveScan(null);
          setSelectedFindingId(null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof UnauthorizedError) {
          await onUnauthorized();
          return;
        }
      }
    },
    [token, onUnauthorized]
  );

  useEffect(() => {
    if (!selectedWsId) return;
    const controller = new AbortController();
    void loadHistory(selectedWsId, controller.signal);
    return () => controller.abort();
  }, [selectedWsId, loadHistory]);

  const selectedFinding = useMemo(
    () =>
      activeScan?.findings.find((f) => f.id === selectedFindingId) ?? null,
    [activeScan, selectedFindingId]
  );

  const loadVersionsForFinding = useCallback(
    async (finding: DebugFinding | null) => {
      if (!finding) {
        setVersions([]);
        return;
      }
      try {
        const v = await listFileVersions(
          token,
          finding.workspace_id,
          finding.file_path
        );
        setVersions(v);
      } catch {
        setVersions([]);
      }
    },
    [token]
  );

  useEffect(() => {
    void loadVersionsForFinding(selectedFinding);
  }, [selectedFinding, loadVersionsForFinding]);

  const filteredFindings = useMemo(() => {
    if (!activeScan) return [];
    if (severityFilter === 'All') return activeScan.findings;
    return activeScan.findings.filter((f) => f.severity === severityFilter);
  }, [activeScan, severityFilter]);

  const groupedByFile = useMemo(() => {
    const groups: Record<string, DebugFinding[]> = {};
    for (const f of filteredFindings) {
      groups[f.file_path] = groups[f.file_path] ?? [];
      groups[f.file_path].push(f);
    }
    return groups;
  }, [filteredFindings]);

  const updateFindingInState = (updated: DebugFinding) => {
    setActiveScan((prev) =>
      prev
        ? {
            ...prev,
            findings: prev.findings.map((f) =>
              f.id === updated.id ? updated : f
            ),
          }
        : prev
    );
  };

  const handleScan = async () => {
    if (!selectedWsId) return;
    setScanning(true);
    setError(null);
    setNotice(null);
    try {
      const scan = await startDebugScan(token, selectedWsId);
      setActiveScan(scan);
      setScanHistory((prev) => [scan, ...prev]);
      setSelectedFindingId(scan.findings[0]?.id ?? null);
      setNotice(
        `Scan complete: ${scan.scanned_files.length} files scanned, ${scan.findings.length} finding(s).`
      );
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Workspace scan failed');
    } finally {
      setScanning(false);
    }
  };

  const handleGenerateFix = async () => {
    if (!selectedFinding) return;
    setGeneratingFix(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await generateFindingFix(token, selectedFinding.id);
      updateFindingInState(updated);
      setNotice('Fix preview generated. Review the diff before approving.');
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to generate fix preview'
      );
    } finally {
      setGeneratingFix(false);
    }
  };

  const handleDecision = async (decision: 'approve' | 'reject') => {
    if (!selectedFinding) return;
    setDeciding(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await decideFindingFix(
        token,
        selectedFinding.id,
        decision
      );
      updateFindingInState(updated);
      setNotice(
        decision === 'approve'
          ? 'Fix approved. Click Apply Approved Fix to write changes.'
          : 'Fix rejected. Workspace files remain unchanged.'
      );
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to record decision'
      );
    } finally {
      setDeciding(false);
    }
  };

  const handleApplyFix = async () => {
    if (!selectedFinding) return;
    setApplying(true);
    setError(null);
    setNotice(null);
    try {
      const res = await applyFindingFix(token, selectedFinding.id);
      updateFindingInState(res.finding);
      await loadVersionsForFinding(res.finding);
      setNotice(
        `Applied approved fix to ${res.file.path}. Previous version snapshot saved.`
      );
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to apply fix');
    } finally {
      setApplying(false);
    }
  };

  const handleRestoreVersion = async () => {
    if (!restoringVersion || !selectedFinding) return;
    setRestoringSubmitting(true);
    setError(null);
    try {
      await restoreFileVersion(
        token,
        restoringVersion.workspace_id,
        restoringVersion.id
      );
      await loadVersionsForFinding(selectedFinding);
      setRestoringVersion(null);
      setNotice(`Restored ${restoringVersion.file_path} to selected snapshot.`);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to restore version'
      );
    } finally {
      setRestoringSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
          AI Debugging & Code Analysis
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Scan workspace files with deterministic static checks and AI review,
          preview diffs, and apply only explicitly approved fixes.
        </p>
      </div>

      {loadingInit ? (
        <p className="text-sm text-slate-500">Loading workspaces...</p>
      ) : workspaces.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center dark:border-slate-800 dark:bg-slate-900/60">
          <h2 className="text-lg font-semibold">No workspaces available</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Import an approved code generation session into a workspace first.
          </p>
        </div>
      ) : (
        <div className="flex flex-wrap items-end gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900/80">
          <div className="min-w-[240px] flex-1">
            <label
              htmlFor="debug-workspace"
              className="block text-sm font-medium text-slate-700 dark:text-slate-300"
            >
              Target Workspace
            </label>
            <select
              id="debug-workspace"
              value={selectedWsId}
              onChange={(e) => setSelectedWsId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            >
              {workspaces.map((ws) => (
                <option key={ws.id} value={ws.id}>
                  {ws.name} ({ws.file_count} files)
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            disabled={scanning}
            onClick={() => void handleScan()}
            className="rounded-lg bg-indigo-600 px-5 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {scanning ? 'Scanning Workspace...' : 'Scan Workspace'}
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300"
        >
          {error}
        </div>
      )}

      {notice && (
        <div
          role="status"
          className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300"
        >
          {notice}
        </div>
      )}

      {activeScan && (
        <div className="space-y-5">
          {activeScan.is_demo && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-800 dark:text-amber-300">
              <strong>Demo Mode:</strong> {activeScan.provider_label}. Static
              AST/JSON checks are deterministic; AI suggestions are template-based.
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900/80">
            <div className="text-sm text-slate-700 dark:text-slate-300">
              Scanned <strong>{activeScan.scanned_files.length}</strong>{' '}
              file(s) · Skipped{' '}
              <strong>{activeScan.skipped_files.length}</strong> ·{' '}
              <strong>{activeScan.findings.length}</strong> finding(s)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(['All', ...ISSUE_SEVERITIES] as const).map((sev) => (
                <button
                  key={sev}
                  type="button"
                  onClick={() => setSeverityFilter(sev)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                    severityFilter === sev
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700'
                  }`}
                >
                  {sev}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <aside className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Findings by File
              </h2>
              {Object.keys(groupedByFile).length === 0 ? (
                <p className="text-xs text-slate-500">
                  No findings match the selected severity filter.
                </p>
              ) : (
                Object.entries(groupedByFile).map(([filePath, items]) => (
                  <div key={filePath} className="space-y-1.5">
                    <p className="truncate font-mono text-xs font-semibold text-slate-700 dark:text-slate-300">
                      {filePath}
                    </p>
                    {items.map((item) => {
                      const active = item.id === selectedFindingId;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => setSelectedFindingId(item.id)}
                          className={`w-full rounded-lg border px-2.5 py-2 text-left text-xs transition ${
                            active
                              ? 'border-indigo-500 bg-indigo-50 dark:bg-indigo-500/10'
                              : 'border-slate-200 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/60'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${
                                SEVERITY_BADGE[item.severity]
                              }`}
                            >
                              {item.severity}
                            </span>
                            <span className="text-[10px] uppercase text-slate-400">
                              {item.source === 'static' ? 'Static' : 'AI'} ·{' '}
                              {item.fix_status}
                            </span>
                          </div>
                          <p className="mt-1 font-medium text-slate-900 dark:text-slate-100">
                            {item.title}
                          </p>
                        </button>
                      );
                    })}
                  </div>
                ))
              )}
            </aside>

            <section className="space-y-4 lg:col-span-2">
              {!selectedFinding ? (
                <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900/60">
                  Select a finding to view details, generate a fix preview, and
                  compare original vs proposed code.
                </div>
              ) : (
                <>
                  <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900/80">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <p className="font-mono text-xs text-indigo-600 dark:text-indigo-400">
                          {selectedFinding.file_path}
                          {selectedFinding.line_start
                            ? ` (line ${selectedFinding.line_start})`
                            : ''}
                        </p>
                        <h3 className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">
                          {selectedFinding.title}
                        </h3>
                      </div>
                      <div className="flex flex-wrap gap-2 text-xs">
                        <span
                          className={`rounded-full px-2.5 py-0.5 font-semibold ring-1 ring-inset ${
                            SEVERITY_BADGE[selectedFinding.severity]
                          }`}
                        >
                          {selectedFinding.severity}
                        </span>
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                          {selectedFinding.source === 'static'
                            ? 'Static Check'
                            : selectedFinding.source === 'ai_demo'
                              ? 'AI Demo'
                              : 'AI Review'}
                        </span>
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                          Confidence: {selectedFinding.confidence}
                        </span>
                      </div>
                    </div>

                    <div>
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                        Explanation
                      </h4>
                      <p className="mt-1 text-sm text-slate-700 dark:text-slate-300">
                        {selectedFinding.explanation}
                      </p>
                    </div>

                    <div>
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                        Suggested Correction
                      </h4>
                      <p className="mt-1 text-sm text-slate-700 dark:text-slate-300">
                        {selectedFinding.suggested_correction}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 pt-4 dark:border-slate-800">
                      <button
                        type="button"
                        disabled={generatingFix}
                        onClick={() => void handleGenerateFix()}
                        className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                      >
                        {generatingFix
                          ? 'Generating Preview...'
                          : selectedFinding.proposed_code
                            ? 'Regenerate Fix Preview'
                            : 'Generate Fix Preview'}
                      </button>

                      {selectedFinding.proposed_code &&
                        selectedFinding.fix_status !== 'applied' && (
                          <>
                            <button
                              type="button"
                              disabled={deciding}
                              onClick={() => void handleDecision('approve')}
                              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                            >
                              Approve Fix
                            </button>
                            <button
                              type="button"
                              disabled={deciding}
                              onClick={() => void handleDecision('reject')}
                              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-500/20 disabled:opacity-50 dark:text-rose-300"
                            >
                              Reject Fix
                            </button>
                          </>
                        )}

                      {selectedFinding.fix_status === 'approved' && (
                        <button
                          type="button"
                          disabled={applying}
                          onClick={() => void handleApplyFix()}
                          className="rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
                        >
                          {applying ? 'Applying...' : 'Apply Approved Fix'}
                        </button>
                      )}
                    </div>

                    {selectedFinding.original_code !== null &&
                      selectedFinding.proposed_code !== null && (
                        <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            <div>
                              <p className="mb-1 text-xs font-semibold text-slate-500">
                                Original Code
                              </p>
                              <pre className="max-h-64 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs dark:border-slate-800 dark:bg-slate-950">
                                {selectedFinding.original_code}
                              </pre>
                            </div>
                            <div>
                              <p className="mb-1 text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                                Proposed Code
                              </p>
                              <pre className="max-h-64 overflow-auto rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 font-mono text-xs dark:bg-slate-950">
                                {selectedFinding.proposed_code}
                              </pre>
                            </div>
                          </div>
                          {selectedFinding.diff_text && (
                            <div>
                              <p className="mb-1 text-xs font-semibold text-slate-500">
                                Unified Diff
                              </p>
                              <pre className="max-h-48 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs dark:border-slate-800 dark:bg-slate-950">
                                {selectedFinding.diff_text}
                              </pre>
                            </div>
                          )}
                        </div>
                      )}
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/80">
                    <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      File Version History ({versions.length})
                    </h4>
                    {versions.length === 0 ? (
                      <p className="mt-1 text-xs text-slate-500">
                        No snapshots yet for {selectedFinding.file_path}. A
                        snapshot is created automatically before applying any
                        approved fix.
                      </p>
                    ) : (
                      <ul className="mt-2 space-y-1.5">
                        {versions.map((ver) => (
                          <li
                            key={ver.id}
                            className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-1.5 text-xs dark:border-slate-800"
                          >
                            <span>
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
        </div>
      )}

      {scanHistory.length > 0 && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900/80">
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Debugging Scan History
          </h2>
          <div className="mt-3 space-y-2">
            {scanHistory.map((scan) => (
              <div
                key={scan.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-800"
              >
                <span>
                  {new Date(scan.created_at).toLocaleString()} ·{' '}
                  {scan.scanned_files.length} files · {scan.findings.length}{' '}
                  findings
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setActiveScan(scan);
                    setSelectedFindingId(scan.findings[0]?.id ?? null);
                  }}
                  className="font-semibold text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
                >
                  View Scan
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {restoringVersion && (
        <ConfirmDialog
          title="Restore File Version"
          message={`Restore "${restoringVersion.file_path}" to the snapshot from ${new Date(restoringVersion.created_at).toLocaleString()}?`}
          confirmLabel="Restore"
          confirming={restoringSubmitting}
          onConfirm={handleRestoreVersion}
          onCancel={() => setRestoringVersion(null)}
        />
      )}
    </div>
  );
}
