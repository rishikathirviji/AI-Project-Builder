import { useCallback, useEffect, useState } from 'react';
import { fetchHealth } from '../api/health';
import type { HealthResponse } from '../types/health';

type HealthState =
  | { status: 'loading' }
  | { status: 'connected'; data: HealthResponse }
  | { status: 'error'; message: string };

export function HealthStatus() {
  const [state, setState] = useState<HealthState>({ status: 'loading' });

  const checkHealth = useCallback(async (signal?: AbortSignal) => {
    setState({ status: 'loading' });
    try {
      const data = await fetchHealth(signal);
      setState({ status: 'connected', data });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      const message =
        err instanceof Error ? err.message : 'Unable to reach backend service';
      setState({ status: 'error', message });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void checkHealth(controller.signal);
    return () => controller.abort();
  }, [checkHealth]);

  return (
    <section
      aria-label="Backend health status"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/70"
    >
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-sm font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Backend Connection
          </h2>
          <p className="mt-1 text-lg font-semibold text-slate-900 dark:text-slate-100">
            FastAPI Health Check
          </p>
        </div>

        <button
          type="button"
          onClick={() => void checkHealth()}
          className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-sm font-medium text-slate-700 transition hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
        >
          Refresh
        </button>
      </div>

      <div className="mt-4">
        {state.status === 'loading' && (
          <p className="text-sm text-slate-500 dark:text-slate-400">Checking backend status...</p>
        )}

        {state.status === 'connected' && (
          <div className="space-y-2 text-sm">
            <div className="inline-flex items-center gap-2 rounded-full bg-emerald-500/10 px-3 py-1 text-emerald-700 dark:text-emerald-400">
              <span className="h-2 w-2 rounded-full bg-emerald-500 dark:bg-emerald-400" />
              <span>Status: {state.data.status}</span>
            </div>
            <dl className="grid grid-cols-1 gap-2 pt-2 text-slate-700 dark:text-slate-300 sm:grid-cols-3">
              <div>
                <dt className="text-xs text-slate-500">Service</dt>
                <dd className="font-mono">{state.data.service}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Version</dt>
                <dd className="font-mono">{state.data.version}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Environment</dt>
                <dd className="font-mono">{state.data.environment}</dd>
              </div>
            </dl>
          </div>
        )}

        {state.status === 'error' && (
          <div className="space-y-2 text-sm">
            <div className="inline-flex items-center gap-2 rounded-full bg-rose-500/10 px-3 py-1 text-rose-700 dark:text-rose-400">
              <span className="h-2 w-2 rounded-full bg-rose-500 dark:bg-rose-400" />
              <span>Disconnected</span>
            </div>
            <p className="text-slate-600 dark:text-slate-400">{state.message}</p>
          </div>
        )}
      </div>
    </section>
  );
}
