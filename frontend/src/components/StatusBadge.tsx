import type { ProjectStatus } from '../types/project';

const STATUS_STYLES: Record<ProjectStatus, { pill: string; dot: string }> = {
  Planning: {
    pill: 'bg-amber-500/10 text-amber-700 ring-amber-600/20 dark:text-amber-300 dark:ring-amber-400/20',
    dot: 'bg-amber-500 dark:bg-amber-400',
  },
  'In Progress': {
    pill: 'bg-sky-500/10 text-sky-700 ring-sky-600/20 dark:text-sky-300 dark:ring-sky-400/20',
    dot: 'bg-sky-500 dark:bg-sky-400',
  },
  Completed: {
    pill: 'bg-emerald-500/10 text-emerald-700 ring-emerald-600/20 dark:text-emerald-300 dark:ring-emerald-400/20',
    dot: 'bg-emerald-500 dark:bg-emerald-400',
  },
};

export function StatusBadge({ status }: { status: ProjectStatus }) {
  const style = STATUS_STYLES[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${style.pill}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
      {status}
    </span>
  );
}
