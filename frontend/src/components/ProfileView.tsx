import { useAuth } from '../context/AuthContext';

export function ProfileView() {
  const { user, authMode, logout } = useAuth();

  if (!user) return null;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Account & Profile</h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Your authenticated identity and session details.
        </p>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/80">
        <dl className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Email Address
            </dt>
            <dd className="mt-1 text-sm font-medium text-slate-900 dark:text-slate-100">
              {user.email ?? 'Not provided'}
            </dd>
          </div>

          <div>
            <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Authentication Provider
            </dt>
            <dd className="mt-1 text-sm font-medium text-slate-900 dark:text-slate-100">
              {authMode === 'supabase' ? 'Supabase Auth' : 'Local Dev Auth'}
            </dd>
          </div>

          <div className="sm:col-span-2">
            <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              User ID
            </dt>
            <dd className="mt-1 font-mono text-xs text-slate-700 dark:text-slate-300">
              {user.id}
            </dd>
          </div>
        </dl>

        <div className="mt-6 border-t border-slate-200 pt-5 dark:border-slate-800">
          <button
            type="button"
            onClick={() => void logout()}
            className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-sm font-semibold text-rose-700 transition hover:bg-rose-500/20 dark:text-rose-300"
          >
            Sign Out
          </button>
        </div>
      </section>
    </div>
  );
}
