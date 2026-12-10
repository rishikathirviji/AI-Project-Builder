export type ProjectStatus = 'Planning' | 'In Progress' | 'Completed';

export const PROJECT_STATUSES: readonly ProjectStatus[] = [
  'Planning',
  'In Progress',
  'Completed',
] as const;

export interface Project {
  id: string;
  owner_id: string;
  name: string;
  description: string;
  category: string;
  tech_stack: string[];
  status: ProjectStatus;
  created_at: string;
  updated_at: string;
}

export interface ProjectPayload {
  name: string;
  description: string;
  category: string;
  tech_stack: string[];
  status: ProjectStatus;
}
