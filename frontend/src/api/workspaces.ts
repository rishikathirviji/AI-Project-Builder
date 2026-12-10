import { UnauthorizedError } from './projects';
import type {
  FileVersion,
  Workspace,
  WorkspaceEntry,
  WorkspaceFile,
} from '../types/workspace';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as {
      error?: {
        message?: string;
        details?: Array<{ field?: string; message?: string }>;
      };
      detail?: string;
    };
    if (body.error?.details?.length) {
      return body.error.details
        .map((d) => (d.field ? `${d.field}: ${d.message}` : d.message))
        .filter(Boolean)
        .join('; ');
    }
    if (body.error?.message) return body.error.message;
    if (typeof body.detail === 'string') return body.detail;
  } catch {
    // Ignore non-JSON body
  }
  return `Request failed with status ${response.status}`;
}

async function requestWsJson<T>(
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
    const msg = await parseError(response);
    if (response.status === 401) {
      throw new UnauthorizedError(msg);
    }
    throw new Error(msg);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export function importCodeGenToWorkspace(
  token: string,
  sessionId: string,
  name?: string
): Promise<Workspace> {
  return requestWsJson<Workspace>('/api/workspaces/import', token, {
    method: 'POST',
    body: JSON.stringify({
      session_id: sessionId,
      ...(name ? { name } : {}),
    }),
  });
}

export function listWorkspaces(
  token: string,
  signal?: AbortSignal
): Promise<Workspace[]> {
  return requestWsJson<Workspace[]>('/api/workspaces', token, { signal });
}

export function deleteWorkspace(token: string, workspaceId: string): Promise<void> {
  return requestWsJson<void>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}`,
    token,
    { method: 'DELETE' }
  );
}

export function listWorkspaceEntries(
  token: string,
  workspaceId: string,
  search?: string,
  signal?: AbortSignal
): Promise<WorkspaceEntry[]> {
  const qs = search?.trim()
    ? `?search=${encodeURIComponent(search.trim())}`
    : '';
  return requestWsJson<WorkspaceEntry[]>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/entries${qs}`,
    token,
    { signal }
  );
}

export function readWorkspaceFile(
  token: string,
  workspaceId: string,
  path: string
): Promise<WorkspaceFile> {
  return requestWsJson<WorkspaceFile>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/file?path=${encodeURIComponent(path)}`,
    token
  );
}

export function createWorkspaceFile(
  token: string,
  workspaceId: string,
  path: string,
  content = ''
): Promise<WorkspaceFile> {
  return requestWsJson<WorkspaceFile>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/file`,
    token,
    {
      method: 'POST',
      body: JSON.stringify({ path, content }),
    }
  );
}

export function updateWorkspaceFile(
  token: string,
  workspaceId: string,
  path: string,
  content: string
): Promise<WorkspaceFile> {
  return requestWsJson<WorkspaceFile>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/file?path=${encodeURIComponent(path)}`,
    token,
    {
      method: 'PUT',
      body: JSON.stringify({ content }),
    }
  );
}

export function createWorkspaceFolder(
  token: string,
  workspaceId: string,
  path: string
): Promise<{ path: string }> {
  return requestWsJson<{ path: string }>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/folder`,
    token,
    {
      method: 'POST',
      body: JSON.stringify({ path }),
    }
  );
}

export function renameWorkspaceEntry(
  token: string,
  workspaceId: string,
  oldPath: string,
  newPath: string
): Promise<{ old_path: string; new_path: string }> {
  return requestWsJson<{ old_path: string; new_path: string }>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/rename`,
    token,
    {
      method: 'POST',
      body: JSON.stringify({ old_path: oldPath, new_path: newPath }),
    }
  );
}

export function deleteWorkspaceEntry(
  token: string,
  workspaceId: string,
  path: string
): Promise<void> {
  return requestWsJson<void>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/entry?path=${encodeURIComponent(path)}`,
    token,
    { method: 'DELETE' }
  );
}

export function listFileVersions(
  token: string,
  workspaceId: string,
  path: string
): Promise<FileVersion[]> {
  return requestWsJson<FileVersion[]>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/versions?path=${encodeURIComponent(path)}`,
    token
  );
}

export function restoreFileVersion(
  token: string,
  workspaceId: string,
  versionId: string
): Promise<WorkspaceFile> {
  return requestWsJson<WorkspaceFile>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/versions/${encodeURIComponent(versionId)}/restore`,
    token,
    { method: 'POST' }
  );
}

export async function downloadWorkspaceZip(
  token: string,
  workspaceId: string
): Promise<Blob> {
  const response = await fetch(
    `${API_BASE_URL}/api/workspaces/${encodeURIComponent(workspaceId)}/download`,
    {
      method: 'GET',
      headers: { Authorization: `Bearer ${token}` },
    }
  );
  if (!response.ok) {
    const msg = await parseError(response);
    if (response.status === 401) {
      throw new UnauthorizedError(msg);
    }
    throw new Error(msg);
  }
  return response.blob();
}
