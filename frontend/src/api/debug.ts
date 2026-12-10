import { UnauthorizedError } from './projects';
import type { DebugFinding, DebugScan } from '../types/debug';
import type { WorkspaceFile } from '../types/workspace';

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

async function requestDebugJson<T>(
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

  return response.json() as Promise<T>;
}

export function startDebugScan(
  token: string,
  workspaceId: string
): Promise<DebugScan> {
  return requestDebugJson<DebugScan>('/api/debug/scans', token, {
    method: 'POST',
    body: JSON.stringify({ workspace_id: workspaceId }),
  });
}

export function listDebugScans(
  token: string,
  workspaceId?: string,
  signal?: AbortSignal
): Promise<DebugScan[]> {
  const qs = workspaceId
    ? `?workspace_id=${encodeURIComponent(workspaceId)}`
    : '';
  return requestDebugJson<DebugScan[]>(`/api/debug/scans${qs}`, token, {
    signal,
  });
}

export function generateFindingFix(
  token: string,
  findingId: string
): Promise<DebugFinding> {
  return requestDebugJson<DebugFinding>(
    `/api/debug/findings/${encodeURIComponent(findingId)}/fix`,
    token,
    { method: 'POST' }
  );
}

export function decideFindingFix(
  token: string,
  findingId: string,
  decision: 'approve' | 'reject'
): Promise<DebugFinding> {
  return requestDebugJson<DebugFinding>(
    `/api/debug/findings/${encodeURIComponent(findingId)}/decision`,
    token,
    {
      method: 'POST',
      body: JSON.stringify({ decision }),
    }
  );
}

export function applyFindingFix(
  token: string,
  findingId: string
): Promise<{ finding: DebugFinding; file: WorkspaceFile }> {
  return requestDebugJson<{ finding: DebugFinding; file: WorkspaceFile }>(
    `/api/debug/findings/${encodeURIComponent(findingId)}/apply`,
    token,
    { method: 'POST' }
  );
}
