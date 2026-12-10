import type { Project, ProjectPayload, ProjectStatus } from '../types/project';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';

interface ApiErrorShape {
  error?: {
    message?: string;
    details?: Array<{ field?: string; message?: string }>;
  };
  detail?: string;
}

async function parseApiError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiErrorShape;
    if (body.error?.details && body.error.details.length > 0) {
      return body.error.details
        .map((d) => (d.field ? `${d.field}: ${d.message}` : d.message))
        .filter(Boolean)
        .join('; ');
    }
    if (body.error?.message) {
      return body.error.message;
    }
    if (typeof body.detail === 'string') {
      return body.detail;
    }
  } catch {
    // Ignore non-JSON error body
  }
  return `Request failed with status ${response.status}`;
}

export class UnauthorizedError extends Error {
  constructor(message = 'Session expired. Please sign in again.') {
    super(message);
    this.name = 'UnauthorizedError';
  }
}

async function requestJson<T>(
  url: string,
  token: string,
  init?: RequestInit
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${url}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      Authorization: `Bearer ${token}`,
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    const message = await parseApiError(response);
    if (response.status === 401) {
      throw new UnauthorizedError(message);
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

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
