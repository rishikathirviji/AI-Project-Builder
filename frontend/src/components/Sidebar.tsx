export type NavView =
  | 'dashboard'
  | 'planner'
  | 'codegen'
  | 'workspaces'
  | 'debugger'
  | 'profile'
  | 'health';

interface SidebarProps {
  activeView: NavView;
  onSelectView: (view: NavView) => void;
  onCreateProject: () => void;
  theme: 'light' | 'dark';
  onToggleTheme: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  projectCount: number;
  userEmail: string | null;
  onLogout: () => void;
}

export function Sidebar({
  activeView,
  onSelectView,
  onCreateProject,
  theme,
  onToggleTheme,
  mobileOpen,
  onCloseMobile,
  projectCount,
  userEmail,
  onLogout,
}: SidebarProps) {
  const navItems: Array<{ id: NavView; label: string; badge?: number }> = [
    { id: 'dashboard', label: 'Projects Dashboard', badge: projectCount },
    { id: 'planner', label: 'AI Planner' },
    { id: 'codegen', label: 'Code Generator' },
    { id: 'workspaces', label: 'Workspaces' },
    { id: 'debugger', label: 'AI Debugger' },
    { id: 'profile', label: 'Account & Profile' },
    { id: 'health', label: 'System Health' },
  ];

  const handleSelect = (view: NavView) => {
    onSelectView(view);
    onCloseMobile();
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/50 backdrop-blur-sm lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Sidebar navigation"
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform duration-200 dark:border-slate-800 dark:bg-slate-900 lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <div>
            <span className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              AI Project Builder
            </span>
            <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Workspace
            </p>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-md p-1 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800 lg:hidden"
            aria-label="Close sidebar"
          >
            ✕
          </button>
        </div>

        <div className="p-4">
          <button
            type="button"
            onClick={() => {
              onCloseMobile();
              onCreateProject();
            }}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 dark:focus:ring-offset-slate-900"
          >
            <span>+</span>
            <span>Create Project</span>
          </button>
        </div>

        <nav className="flex-1 space-y-1 px-3">
          {navItems.map((item) => {
            const isActive = activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelect(item.id)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm font-medium transition ${
                  isActive
                    ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300'
                    : 'text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
                }`}
              >
                <span>{item.label}</span>
                {typeof item.badge === 'number' && (
                  <span className="rounded-full bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="space-y-3 border-t border-slate-200 p-4 dark:border-slate-800">
          {userEmail && (
            <div className="truncate rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600 dark:bg-slate-800/70 dark:text-slate-300">
              {userEmail}
            </div>
          )}

          <button
            type="button"
            onClick={onToggleTheme}
            className="flex w-full items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <span>Theme</span>
            <span className="text-xs font-semibold uppercase tracking-wide text-indigo-600 dark:text-indigo-400">
              {theme === 'dark' ? 'Dark' : 'Light'}
            </span>
          </button>

          <button
            type="button"
            onClick={onLogout}
            className="w-full rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm font-medium text-rose-700 transition hover:bg-rose-500/20 dark:text-rose-300"
          >
            Sign Out
          </button>
        </div>
      </aside>
    </>
  );
}
