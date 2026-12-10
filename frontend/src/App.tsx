import { useCallback, useEffect, useState } from 'react';
import {
  UnauthorizedError,
  createProject,
  deleteProject,
  getProject,
  listProjects,
  updateProject,
} from './api/projects';
import { AuthPage } from './components/AuthPage';
import { CodeGenView } from './components/CodeGenView';
import { ConfirmDialog } from './components/ConfirmDialog';
import { DebugView } from './components/DebugView';
import { HealthStatus } from './components/HealthStatus';
import { PlannerView } from './components/PlannerView';
import { ProfileView } from './components/ProfileView';
import { ProjectCard } from './components/ProjectCard';
import { ProjectDetails } from './components/ProjectDetails';
import { ProjectFormModal } from './components/ProjectFormModal';
import { Sidebar, type NavView } from './components/Sidebar';
import { WorkspaceView } from './components/WorkspaceView';
import { AuthProvider, useAuth } from './context/AuthContext';
import {
  PROJECT_STATUSES,
  type Project,
  type ProjectPayload,
  type ProjectStatus,
} from './types/project';

type Theme = 'light' | 'dark';

function getInitialTheme(): Theme {
  if (typeof window === 'undefined') return 'dark';
  const stored = window.localStorage.getItem('ai-project-builder-theme');
  if (stored === 'light' || stored === 'dark') return stored;
  return window.matchMedia('(prefers-color-scheme: dark)').matches
    ? 'dark'
    : 'light';
}

function getHashRoute(): string {
  return window.location.hash || '#/dashboard';
}

function AppShell() {
  const { user, accessToken, loading: authLoading, logout } = useAuth();

  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const [hashRoute, setHashRoute] = useState<string>(getHashRoute);
  const [activeView, setActiveView] = useState<NavView>('dashboard');
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | 'All'>('All');

  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [plannerProject, setPlannerProject] = useState<Project | null>(null);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(
    null
  );
  const [formModalOpen, setFormModalOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [deletingProject, setDeletingProject] = useState<Project | null>(null);
  const [deleteSubmitting, setDeleteSubmitting] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('dark', theme === 'dark');
    window.localStorage.setItem('ai-project-builder-theme', theme);
  }, [theme]);

  useEffect(() => {
    const onHashChange = () => setHashRoute(getHashRoute());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  // Route protection redirects
  useEffect(() => {
    if (authLoading) return;

    if (!user) {
      if (hashRoute !== '#/login' && hashRoute !== '#/register') {
        window.location.hash = '#/login';
        setHashRoute('#/login');
      }
      return;
    }

    if (hashRoute === '#/login' || hashRoute === '#/register' || !hashRoute) {
      window.location.hash = '#/dashboard';
      setHashRoute('#/dashboard');
    }
  }, [authLoading, user, hashRoute]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearchQuery(searchQuery);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const loadProjects = useCallback(
    async (signal?: AbortSignal) => {
      if (!accessToken) {
        setProjects([]);
        setLoading(false);
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const data = await listProjects(
          accessToken,
          { search: debouncedSearchQuery, status: statusFilter },
          signal
        );
        setProjects(data);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        if (err instanceof UnauthorizedError) {
          await logout();
          return;
        }
        setError(
          err instanceof Error ? err.message : 'Failed to load projects'
        );
      } finally {
        setLoading(false);
      }
    },
    [accessToken, debouncedSearchQuery, statusFilter, logout]
  );

  useEffect(() => {
    if (!user || !accessToken) return;
    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => controller.abort();
  }, [user, accessToken, loadProjects]);

  const toggleTheme = () =>
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));

  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-slate-600 dark:bg-slate-950 dark:text-slate-400">
        <p className="text-sm font-medium">Restoring session...</p>
      </div>
    );
  }

  if (!user || !accessToken) {
    const mode = hashRoute === '#/register' ? 'register' : 'login';
    return (
      <AuthPage
        mode={mode}
        onSwitchMode={(nextMode) => {
          const target = nextMode === 'register' ? '#/register' : '#/login';
          window.location.hash = target;
          setHashRoute(target);
        }}
        theme={theme}
        onToggleTheme={toggleTheme}
      />
    );
  }

  const handleOpenCreate = () => {
    setEditingProject(null);
    setFormError(null);
    setFormModalOpen(true);
  };

  const handleOpenEdit = (project: Project) => {
    setEditingProject(project);
    setFormError(null);
    setFormModalOpen(true);
  };

  const handleSelectProject = async (project: Project) => {
    setSelectedProject(project);
    setActiveView('dashboard');
    try {
      const fresh = await getProject(accessToken, project.id);
      setSelectedProject(fresh);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await logout();
      }
    }
  };

  const handleFormSubmit = async (payload: ProjectPayload) => {
    setFormSubmitting(true);
    setFormError(null);
    try {
      if (editingProject) {
        const updated = await updateProject(
          accessToken,
          editingProject.id,
          payload
        );
        setProjects((prev) =>
          prev.map((item) => (item.id === updated.id ? updated : item))
        );
        if (selectedProject?.id === updated.id) {
          setSelectedProject(updated);
        }
      } else {
        await createProject(accessToken, payload);
      }
      setFormModalOpen(false);
      setEditingProject(null);
      await loadProjects();
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await logout();
        return;
      }
      setFormError(
        err instanceof Error ? err.message : 'Failed to save project'
      );
    } finally {
      setFormSubmitting(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deletingProject) return;
    setDeleteSubmitting(true);
    try {
      await deleteProject(accessToken, deletingProject.id);
      setProjects((prev) =>
        prev.filter((item) => item.id !== deletingProject.id)
      );
      if (selectedProject?.id === deletingProject.id) {
        setSelectedProject(null);
      }
      setDeletingProject(null);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await logout();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to delete project'
      );
      setDeletingProject(null);
    } finally {
      setDeleteSubmitting(false);
    }
  };

  const statusTabs: Array<ProjectStatus | 'All'> = ['All', ...PROJECT_STATUSES];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <Sidebar
        activeView={activeView}
        onSelectView={(view) => {
          setActiveView(view);
          if (view !== 'dashboard') setSelectedProject(null);
        }}
        onCreateProject={handleOpenCreate}
        theme={theme}
        onToggleTheme={toggleTheme}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        projectCount={projects.length}
        userEmail={user.email}
        onLogout={() => void logout()}
      />

      <div className="flex flex-1 flex-col">
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-slate-200 bg-white/80 px-4 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-950/80 lg:hidden">
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(true)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-700 dark:border-slate-800 dark:text-slate-200"
            aria-label="Open navigation menu"
          >
            Menu
          </button>
          <span className="text-sm font-semibold">AI Project Builder</span>
          <button
            type="button"
            onClick={handleOpenCreate}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white"
          >
            + New
          </button>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 lg:px-8">
          {activeView === 'planner' ? (
            <PlannerView
              token={accessToken}
              projects={projects}
              initialProject={plannerProject}
              onUnauthorized={logout}
            />
          ) : activeView === 'codegen' ? (
            <CodeGenView
              token={accessToken}
              onUnauthorized={logout}
              onImportedWorkspace={(wsId) => {
                setActiveWorkspaceId(wsId);
                setActiveView('workspaces');
              }}
            />
          ) : activeView === 'workspaces' ? (
            <WorkspaceView
              token={accessToken}
              initialWorkspaceId={activeWorkspaceId}
              onUnauthorized={logout}
            />
          ) : activeView === 'debugger' ? (
            <DebugView token={accessToken} onUnauthorized={logout} />
          ) : activeView === 'profile' ? (
            <ProfileView />
          ) : activeView === 'health' ? (
            <div className="space-y-6">
              <div>
                <h1 className="text-2xl font-bold tracking-tight">
                  System Health
                </h1>
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
                  Live connectivity check between the React frontend and FastAPI
                  backend.
                </p>
              </div>
              <HealthStatus />
            </div>
          ) : selectedProject ? (
            <ProjectDetails
              project={selectedProject}
              onBack={() => setSelectedProject(null)}
              onOpenPlanner={(project) => {
                setPlannerProject(project);
                setActiveView('planner');
              }}
              onEdit={handleOpenEdit}
              onDelete={setDeletingProject}
            />
          ) : (
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
                    Projects Dashboard
                  </h1>
                  <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
                    Manage your software ideas, track progress, and organize
                    technology stacks.
                  </p>
                </div>

                <button
                  type="button"
                  onClick={handleOpenCreate}
                  className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
                >
                  <span>+</span>
                  <span>Create Project</span>
                </button>
              </div>

              <div className="flex flex-col gap-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900/70 sm:flex-row sm:items-center sm:justify-between">
                <div className="relative flex-1">
                  <label htmlFor="project-search" className="sr-only">
                    Search projects
                  </label>
                  <input
                    id="project-search"
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search by name, category, description, or tech stack..."
                    className="w-full rounded-lg border border-slate-300 bg-slate-50 px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-1 focus:ring-indigo-500 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100 dark:focus:bg-slate-950"
                  />
                </div>

                <div
                  role="tablist"
                  aria-label="Filter projects by status"
                  className="flex flex-wrap gap-1.5"
                >
                  {statusTabs.map((tab) => {
                    const active = statusFilter === tab;
                    return (
                      <button
                        key={tab}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        onClick={() => setStatusFilter(tab)}
                        className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                          active
                            ? 'bg-indigo-600 text-white'
                            : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700'
                        }`}
                      >
                        {tab}
                      </button>
                    );
                  })}
                </div>
              </div>

              {error && (
                <div
                  role="alert"
                  className="flex items-center justify-between gap-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-700 dark:text-rose-300"
                >
                  <span>{error}</span>
                  <button
                    type="button"
                    onClick={() => void loadProjects()}
                    className="rounded-lg border border-rose-500/30 px-3 py-1 text-xs font-semibold hover:bg-rose-500/10"
                  >
                    Retry
                  </button>
                </div>
              )}

              {loading ? (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                  {[1, 2, 3].map((n) => (
                    <div
                      key={n}
                      className="h-52 animate-pulse rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900/60"
                    />
                  ))}
                </div>
              ) : projects.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center dark:border-slate-800 dark:bg-slate-900/40">
                  <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                    {searchQuery || statusFilter !== 'All'
                      ? 'No matching projects'
                      : 'No projects yet'}
                  </h2>
                  <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
                    {searchQuery || statusFilter !== 'All'
                      ? 'Try adjusting your search query or status filter.'
                      : 'Create your first software project to get started.'}
                  </p>
                  {!searchQuery && statusFilter === 'All' && (
                    <button
                      type="button"
                      onClick={handleOpenCreate}
                      className="mt-5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500"
                    >
                      + Create Project
                    </button>
                  )}
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                  {projects.map((project) => (
                    <ProjectCard
                      key={project.id}
                      project={project}
                      onSelect={(p) => void handleSelectProject(p)}
                      onEdit={handleOpenEdit}
                      onDelete={setDeletingProject}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </main>
      </div>

      {formModalOpen && (
        <ProjectFormModal
          initialProject={editingProject}
          submitting={formSubmitting}
          errorMessage={formError}
          onSubmit={handleFormSubmit}
          onClose={() => {
            setFormModalOpen(false);
            setEditingProject(null);
          }}
        />
      )}

      {deletingProject && (
        <ConfirmDialog
          title="Delete Project"
          message={`Are you sure you want to delete "${deletingProject.name}"? This action cannot be undone.`}
          confirming={deleteSubmitting}
          onConfirm={handleConfirmDelete}
          onCancel={() => setDeletingProject(null)}
        />
      )}
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}

export default App;
