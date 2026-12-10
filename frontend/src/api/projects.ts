import { requestJson } from './http';
import type { Project, ProjectPayload, ProjectStatus } from '../types/project';

export { UnauthorizedError } from './http';

export function listProjects(
  token: string,
  params?: { search?: string; status?: ProjectStatus | 'All' },
  signal?: AbortSignal
): Promise<Project[]> {
  const query = new URLSearchParams();
  if (params?.search?.trim()) {
    query.set('search', params.search.trim());
  }
  if (params?.status && params.status !== 'All') {
    query.set('status', params.status);
  }
  const qs = query.toString();
  return requestJson<Project[]>(`/api/projects${qs ? `?${qs}` : ''}`, token, {
    signal,
  });
}

export function getProject(
  token: string,
  id: string,
  signal?: AbortSignal
): Promise<Project> {
  return requestJson<Project>(
    `/api/projects/${encodeURIComponent(id)}`,
    token,
    { signal }
  );
}

export function createProject(
  token: string,
  payload: ProjectPayload
): Promise<Project> {
  return requestJson<Project>('/api/projects', token, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function updateProject(
  token: string,
  id: string,
  payload: ProjectPayload
): Promise<Project> {
  return requestJson<Project>(
    `/api/projects/${encodeURIComponent(id)}`,
    token,
    {
      method: 'PUT',
      body: JSON.stringify(payload),
    }
  );
}

export function deleteProject(token: string, id: string): Promise<void> {
  return requestJson<void>(
    `/api/projects/${encodeURIComponent(id)}`,
    token,
    { method: 'DELETE' }
  );
}
