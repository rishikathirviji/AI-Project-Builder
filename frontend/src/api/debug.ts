import { requestJson } from './http';
import type { DebugFinding, DebugScan } from '../types/debug';
import type { WorkspaceFile } from '../types/workspace';

export function startDebugScan(
  token: string,
  workspaceId: string
): Promise<DebugScan> {
  return requestJson<DebugScan>('/api/debug/scans', token, {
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
  return requestJson<DebugScan[]>(`/api/debug/scans${qs}`, token, {
    signal,
  });
}

export function generateFindingFix(
  token: string,
  findingId: string
): Promise<DebugFinding> {
  return requestJson<DebugFinding>(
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
  return requestJson<DebugFinding>(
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
  return requestJson<{ finding: DebugFinding; file: WorkspaceFile }>(
    `/api/debug/findings/${encodeURIComponent(findingId)}/apply`,
    token,
    { method: 'POST' }
  );
}
