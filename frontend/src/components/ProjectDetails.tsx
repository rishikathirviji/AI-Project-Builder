import type { Project } from '../types/project';
import { StatusBadge } from './StatusBadge';

interface ProjectDetailsProps {
  project: Project;
  onBack: () => void;
  onOpenPlanner: (project: Project) => void;
  onEdit: (project: Project) => void;
  onDelete: (project: Project) => void;
}

export function ProjectDetails({
  project,
  onBack,
  onOpenPlanner,
  onEdit,
  onDelete,
}: ProjectDetailsProps) {
  const formatTimestamp = (iso: string) =>
    new Date(iso).toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
        >
          ← Back to Projects
        </button>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onOpenPlanner(project)}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500"
          >
            AI Planner
          </button>
          <button
            type="button"
            onClick={() => onEdit(project)}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            Edit Project
          </button>
          <button
            type="button"
            onClick={() => onDelete(project)}
            className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-500"
          >
            Delete Project
          </button>
        </div>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900/80">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-5 dark:border-slate-800">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              {project.category}
            </p>
            <h1 className="mt-1 text-2xl font-bold text-slate-900 dark:text-slate-100">
              {project.name}
            </h1>
          </div>
          <StatusBadge status={project.status} />
        </div>

        <div className="mt-6 space-y-6">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Description
            </h2>
            <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-700 dark:text-slate-300">
              {project.description}
            </p>
          </div>

          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Technology Stack
            </h2>
            <div className="mt-2 flex flex-wrap gap-2">
              {project.tech_stack.map((tech) => (
                <span
                  key={tech}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                >
                  {tech}
                </span>
              ))}
            </div>
          </div>

          <dl className="grid grid-cols-1 gap-4 border-t border-slate-200 pt-5 text-sm dark:border-slate-800 sm:grid-cols-3">
            <div>
              <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Project ID
              </dt>
              <dd className="mt-1 font-mono text-xs text-slate-700 dark:text-slate-300">
                {project.id}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Created Date
              </dt>
              <dd className="mt-1 text-slate-700 dark:text-slate-300">
                {formatTimestamp(project.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Updated Date
              </dt>
              <dd className="mt-1 text-slate-700 dark:text-slate-300">
                {formatTimestamp(project.updated_at)}
              </dd>
            </div>
          </dl>
        </div>
      </section>
    </div>
  );
}
