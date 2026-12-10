import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  deletePlan,
  generatePlan,
  listPlans,
  savePlan,
  updatePlan,
} from '../api/plans';
import { UnauthorizedError } from '../api/projects';
import { ConfirmDialog } from './ConfirmDialog';
import {
  PROJECT_COMPLEXITIES,
  type PlanSections,
  type ProjectComplexity,
  type SavedPlan,
} from '../types/plan';
import type { Project } from '../types/project';

interface PlannerViewProps {
  token: string;
  projects: Project[];
  initialProject?: Project | null;
  onUnauthorized: () => Promise<void>;
}

const TEXT_SECTIONS: Array<{
  key: keyof Pick<
    PlanSections,
    | 'project_overview'
    | 'problem_statement'
    | 'proposed_solution'
    | 'frontend_architecture'
    | 'backend_architecture'
    | 'database_design'
    | 'folder_structure'
    | 'testing_strategy'
    | 'deployment_suggestions'
  >;
  label: string;
  mono?: boolean;
}> = [
  { key: 'project_overview', label: 'Project Overview' },
  { key: 'problem_statement', label: 'Problem Statement' },
  { key: 'proposed_solution', label: 'Proposed Solution' },
  { key: 'frontend_architecture', label: 'Frontend Architecture' },
  { key: 'backend_architecture', label: 'Backend Architecture' },
  { key: 'database_design', label: 'Database Design' },
  { key: 'folder_structure', label: 'Folder Structure', mono: true },
  { key: 'testing_strategy', label: 'Testing Strategy' },
  { key: 'deployment_suggestions', label: 'Deployment Suggestions' },
];

const LIST_SECTIONS: Array<{
  key: keyof Pick<
    PlanSections,
    | 'target_users'
    | 'core_features'
    | 'optional_features'
    | 'recommended_tech_stack'
    | 'api_endpoint_suggestions'
    | 'potential_challenges'
  >;
  label: string;
}> = [
  { key: 'target_users', label: 'Target Users' },
  { key: 'core_features', label: 'Core Features' },
  { key: 'optional_features', label: 'Optional Features' },
  { key: 'recommended_tech_stack', label: 'Recommended Technology Stack' },
  { key: 'api_endpoint_suggestions', label: 'API Endpoint Suggestions' },
  { key: 'potential_challenges', label: 'Potential Challenges' },
];

export function PlannerView({
  token,
  projects,
  initialProject,
  onUnauthorized,
}: PlannerViewProps) {
  const [selectedProjectId, setSelectedProjectId] = useState<string>(
    initialProject?.id ?? ''
  );
  const [idea, setIdea] = useState(initialProject?.name ?? '');
  const [description, setDescription] = useState(
    initialProject?.description ?? ''
  );
  const [complexity, setComplexity] =
    useState<ProjectComplexity>('Intermediate');

  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);

  const [currentPlan, setCurrentPlan] = useState<PlanSections | null>(null);
  const [activeSavedId, setActiveSavedId] = useState<string | null>(null);
  const [providerMode, setProviderMode] = useState<string>('demo');
  const [providerLabel, setProviderLabel] = useState<string>('');
  const [isDemo, setIsDemo] = useState<boolean>(false);
  const [editMode, setEditMode] = useState<boolean>(false);

  const [savedPlans, setSavedPlans] = useState<SavedPlan[]>([]);
  const [loadingSaved, setLoadingSaved] = useState(true);
  const [confirmRegenerateOpen, setConfirmRegenerateOpen] = useState(false);

  useEffect(() => {
    if (initialProject) {
      setSelectedProjectId(initialProject.id);
      setIdea(initialProject.name);
      setDescription(initialProject.description);
    }
  }, [initialProject]);

  const loadSavedPlans = useCallback(
    async (signal?: AbortSignal) => {
      setLoadingSaved(true);
      try {
        const items = await listPlans(
          token,
          selectedProjectId || undefined,
          signal
        );
        setSavedPlans(items);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof UnauthorizedError) {
          await onUnauthorized();
          return;
        }
      } finally {
        setLoadingSaved(false);
      }
    },
    [token, selectedProjectId, onUnauthorized]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSavedPlans(controller.signal);
    return () => controller.abort();
  }, [loadSavedPlans]);

  const handleProjectChange = (projectId: string) => {
    setSelectedProjectId(projectId);
    const match = projects.find((p) => p.id === projectId);
    if (match) {
      setIdea(match.name);
      setDescription(match.description);
    }
  };

  const runGenerate = async () => {
    setError(null);
    setSaveNotice(null);

    if (idea.trim().length < 3) {
      setError('Please enter a project idea (at least 3 characters).');
      return;
    }
    if (description.trim().length < 10) {
      setError('Please enter a description (at least 10 characters).');
      return;
    }

    setGenerating(true);
    try {
      const res = await generatePlan(token, {
        project_id: selectedProjectId || null,
        idea: idea.trim(),
        description: description.trim(),
        complexity,
      });
      setCurrentPlan(res.plan);
      setProviderMode(res.provider_mode);
      setProviderLabel(res.provider_label);
      setIsDemo(res.is_demo);
      setActiveSavedId(null);
      setEditMode(false);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(
        err instanceof Error ? err.message : 'Failed to generate project plan'
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (currentPlan) {
      setConfirmRegenerateOpen(true);
      return;
    }
    void runGenerate();
  };

  const handleSave = async () => {
    if (!currentPlan) return;
    setSaving(true);
    setError(null);
    setSaveNotice(null);
    try {
      if (activeSavedId) {
        const updated = await updatePlan(token, activeSavedId, {
          idea: idea.trim(),
          description: description.trim(),
          complexity,
          plan: currentPlan,
        });
        setCurrentPlan(updated.plan);
        setSaveNotice('Plan changes saved.');
      } else {
        const created = await savePlan(token, {
          project_id: selectedProjectId || null,
          idea: idea.trim(),
          description: description.trim(),
          complexity,
          provider_mode: providerMode,
          is_demo: isDemo,
          plan: currentPlan,
        });
        setActiveSavedId(created.id);
        setSaveNotice('Plan saved to your workspace.');
      }
      setEditMode(false);
      await loadSavedPlans();
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to save plan');
    } finally {
      setSaving(false);
    }
  };

  const handleLoadSaved = (saved: SavedPlan) => {
    setSelectedProjectId(saved.project_id ?? '');
    setIdea(saved.idea);
    setDescription(saved.description);
    setComplexity(saved.complexity);
    setCurrentPlan(saved.plan);
    setProviderMode(saved.provider_mode);
    setIsDemo(saved.is_demo);
    setProviderLabel(
      saved.is_demo
        ? 'Saved Demo Plan (Template Planner)'
        : `Saved Plan (${saved.provider_mode})`
    );
    setActiveSavedId(saved.id);
    setEditMode(false);
    setSaveNotice(null);
    setError(null);
  };

  const handleDeleteSaved = async (planId: string) => {
    try {
      await deletePlan(token, planId);
      if (activeSavedId === planId) {
        setActiveSavedId(null);
      }
      await loadSavedPlans();
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        await onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to delete plan');
    }
  };

  const toggleChecklistTask = (taskId: string) => {
    if (!currentPlan) return;
    setCurrentPlan({
      ...currentPlan,
      task_checklist: currentPlan.task_checklist.map((item) =>
        item.id === taskId ? { ...item, completed: !item.completed } : item
      ),
    });
  };

  const completedCount = currentPlan
    ? currentPlan.task_checklist.filter((t) => t.completed).length
    : 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
          AI Project Planner
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Turn a software idea into a structured 17-section architecture,
          milestone roadmap, and task checklist.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/80"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="planner-project"
              className="block text-sm font-medium text-slate-700 dark:text-slate-300"
            >
              Link to Project (optional)
            </label>
            <select
              id="planner-project"
              value={selectedProjectId}
              onChange={(e) => handleProjectChange(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            >
              <option value="">Standalone Plan</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="planner-complexity"
              className="block text-sm font-medium text-slate-700 dark:text-slate-300"
            >
              Project Complexity
            </label>
            <select
              id="planner-complexity"
              value={complexity}
              onChange={(e) =>
                setComplexity(e.target.value as ProjectComplexity)
              }
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            >
              {PROJECT_COMPLEXITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label
            htmlFor="planner-idea"
            className="block text-sm font-medium text-slate-700 dark:text-slate-300"
          >
            Project Idea
          </label>
          <input
            id="planner-idea"
            type="text"
            required
            minLength={3}
            maxLength={200}
            value={idea}
            onChange={(e) => setIdea(e.target.value)}
            placeholder="e.g., Personal Habit & Study Tracker"
            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
          />
        </div>

        <div>
          <label
            htmlFor="planner-description"
            className="block text-sm font-medium text-slate-700 dark:text-slate-300"
          >
            Idea Description & Goals
          </label>
          <textarea
            id="planner-description"
            required
            minLength={10}
            maxLength={4000}
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe who it's for, key workflows, and any constraints..."
            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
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

        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="submit"
            disabled={generating}
            className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {generating
              ? 'Generating Plan...'
              : currentPlan
                ? 'Regenerate Plan'
                : 'Generate Plan'}
          </button>
        </div>
      </form>

      {currentPlan && (
        <div className="space-y-5">
          {isDemo && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-800 dark:text-amber-300">
              <strong>Demo Mode:</strong> {providerLabel}. This output is a
              structured template rather than a live LLM response.
            </div>
          )}

          {!isDemo && providerLabel && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-800 dark:text-emerald-300">
              Generated with <strong>{providerLabel}</strong>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900/80">
            <div className="text-sm font-medium text-slate-700 dark:text-slate-300">
              Checklist Progress: {completedCount} /{' '}
              {currentPlan.task_checklist.length} tasks
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setEditMode((prev) => !prev)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                {editMode ? 'Done Editing' : 'Edit Plan'}
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSave()}
                className="rounded-lg bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                {saving
                  ? 'Saving...'
                  : activeSavedId
                    ? 'Save Changes'
                    : 'Save Plan'}
              </button>
            </div>
          </div>

          {saveNotice && (
            <div
              role="status"
              className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300"
            >
              {saveNotice}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {TEXT_SECTIONS.map(({ key, label, mono }) => (
              <section
                key={key}
                className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900/80"
              >
                <h2 className="text-sm font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                  {label}
                </h2>
                {editMode ? (
                  <textarea
                    rows={mono ? 5 : 4}
                    value={currentPlan[key]}
                    onChange={(e) =>
                      setCurrentPlan({ ...currentPlan, [key]: e.target.value })
                    }
                    className={`mt-2 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100 ${
                      mono ? 'font-mono text-xs' : ''
                    }`}
                  />
                ) : (
                  <p
                    className={`mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-700 dark:text-slate-300 ${
                      mono ? 'font-mono text-xs' : ''
                    }`}
                  >
                    {currentPlan[key]}
                  </p>
                )}
              </section>
            ))}

            {LIST_SECTIONS.map(({ key, label }) => (
              <section
                key={key}
                className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900/80"
              >
                <h2 className="text-sm font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                  {label}
                </h2>
                {editMode ? (
                  <textarea
                    rows={4}
                    value={currentPlan[key].join('\n')}
                    onChange={(e) =>
                      setCurrentPlan({
                        ...currentPlan,
                        [key]: e.target.value
                          .split('\n')
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                    className="mt-2 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                ) : (
                  <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm text-slate-700 dark:text-slate-300">
                    {currentPlan[key].map((item, idx) => (
                      <li key={`${key}-${idx}`}>{item}</li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>

          <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900/80">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              Development Milestones
            </h2>
            <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
              {currentPlan.development_milestones.map((ms, idx) => (
                <div
                  key={`${ms.title}-${idx}`}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-950/60"
                >
                  <h3 className="font-semibold text-slate-900 dark:text-slate-100">
                    {ms.title}
                  </h3>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
                    {ms.description}
                  </p>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-700 dark:text-slate-300">
                    {ms.tasks.map((t, tIdx) => (
                      <li key={tIdx}>{t}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900/80">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              Task Checklist
            </h2>
            <ul className="mt-3 space-y-2">
              {currentPlan.task_checklist.map((task) => (
                <li
                  key={task.id}
                  className="flex items-start gap-3 rounded-lg border border-slate-100 px-3 py-2 dark:border-slate-800"
                >
                  <input
                    id={`task-${task.id}`}
                    type="checkbox"
                    checked={task.completed}
                    onChange={() => toggleChecklistTask(task.id)}
                    className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                  />
                  <label
                    htmlFor={`task-${task.id}`}
                    className={`flex-1 cursor-pointer text-sm ${
                      task.completed
                        ? 'text-slate-400 line-through dark:text-slate-500'
                        : 'text-slate-800 dark:text-slate-200'
                    }`}
                  >
                    <span>{task.title}</span>
                    <span className="ml-2 text-xs text-slate-400">
                      ({task.milestone})
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/80">
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
          Saved Plans
        </h2>
        {loadingSaved ? (
          <p className="mt-3 text-sm text-slate-500">Loading saved plans...</p>
        ) : savedPlans.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">
            No saved plans yet. Generate a plan above and click Save Plan.
          </p>
        ) : (
          <div className="mt-4 space-y-2">
            {savedPlans.map((saved) => (
              <div
                key={saved.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-3 dark:border-slate-800"
              >
                <div>
                  <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    {saved.idea}
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {saved.complexity} ·{' '}
                    {saved.is_demo ? 'Demo Mode' : saved.provider_mode} ·{' '}
                    {new Date(saved.updated_at).toLocaleDateString()}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleLoadSaved(saved)}
                    className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                  >
                    Open
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteSaved(saved.id)}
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

      {confirmRegenerateOpen && (
        <ConfirmDialog
          title="Regenerate Project Plan"
          message="Generating a new plan will replace the currently displayed plan in the editor. Unsaved edits will be lost."
          confirmLabel="Regenerate"
          confirming={generating}
          onConfirm={async () => {
            setConfirmRegenerateOpen(false);
            await runGenerate();
          }}
          onCancel={() => setConfirmRegenerateOpen(false)}
        />
      )}
    </div>
  );
}
