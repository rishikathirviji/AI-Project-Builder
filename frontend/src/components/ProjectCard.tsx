import type { Project } from '../types/project';
import { StatusBadge } from './StatusBadge';

interface ProjectCardProps {
  project: Project;
  onSelect: (project: Project) => void;
  onEdit: (project: Project) => void;
  onDelete: (project: Project) => void;
}

export function ProjectCard({
  project,
  onSelect,
  onEdit,
  onDelete,
}: ProjectCardProps) {
  const formattedUpdated = new Date(project.updated_at).toLocaleDateString(
    undefined,
    { year: 'numeric', month: 'short', day: 'numeric' }
  );

  return (
    <article className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300 dark:border-slate-800 dark:bg-slate-900/80 dark:hover:border-indigo-500/40">
      <div>
        <div className="flex items-start justify-between gap-3">
          <button
            type="button"
            onClick={() => onSelect(project)}
            className="text-left text-lg font-semibold text-slate-900 transition hover:text-indigo-600 dark:text-slate-100 dark:hover:text-indigo-400"
          >
            {project.name}
          </button>
          <StatusBadge status={project.status} />
        </div>

        <p className="mt-1 text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
          {project.category}
        </p>

        <p className="mt-3 line-clamp-3 text-sm text-slate-600 dark:text-slate-300">
          {project.description}
        </p>

        <div className="mt-4 flex flex-wrap gap-1.5">
          {project.tech_stack.map((tech) => (
            <span
              key={tech}
              className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300"
            >
              {tech}
            </span>
          ))}
        </div>
      </div>

      <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
        <span>Updated {formattedUpdated}</span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onSelect(project)}
            className="font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
          >
            Details
          </button>
          <button
            type="button"
            onClick={() => onEdit(project)}
            className="font-medium text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
          >
            Edit
          </button>
          <button
            type="button"
            onClick={() => onDelete(project)}
            className="font-medium text-rose-600 hover:text-rose-500 dark:text-rose-400"
          >
            Delete
          </button>
        </div>
      </div>
    </article>
  );
}
