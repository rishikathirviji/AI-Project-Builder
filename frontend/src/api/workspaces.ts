import { requestBlob, requestJson } from './http';
import type {
  FileVersion,
  Workspace,
  WorkspaceEntry,
  WorkspaceFile,
} from '../types/workspace';

export function importCodeGenToWorkspace(
  token: string,
  sessionId: string,
  name?: string
): Promise<Workspace> {
  return requestJson<Workspace>('/api/workspaces/import', token, {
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
  return requestJson<Workspace[]>('/api/workspaces', token, { signal });
}

export function deleteWorkspace(token: string, workspaceId: string): Promise<void> {
  return requestJson<void>(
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
  return requestJson<WorkspaceEntry[]>(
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
  return requestJson<WorkspaceFile>(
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
  return requestJson<WorkspaceFile>(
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
  return requestJson<WorkspaceFile>(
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
  return requestJson<{ path: string }>(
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
  return requestJson<{ old_path: string; new_path: string }>(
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
  return requestJson<void>(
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
  return requestJson<FileVersion[]>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/versions?path=${encodeURIComponent(path)}`,
    token
  );
}

export function restoreFileVersion(
  token: string,
  workspaceId: string,
  versionId: string
): Promise<WorkspaceFile> {
  return requestJson<WorkspaceFile>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/versions/${encodeURIComponent(versionId)}/restore`,
    token,
    { method: 'POST' }
  );
}

export function downloadWorkspaceZip(
  token: string,
  workspaceId: string
): Promise<Blob> {
  return requestBlob(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/download`,
    token
  );
}
