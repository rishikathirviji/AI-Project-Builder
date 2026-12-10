import { requestBlob, requestJson } from './http';
import type { CodeGenRequest, CodeGenSession } from '../types/codegen';

export function generateCode(
  token: string,
  payload: CodeGenRequest
): Promise<CodeGenSession> {
  return requestJson<CodeGenSession>('/api/codegen/generate', token, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listCodeGenSessions(
  token: string,
  planId?: string,
  signal?: AbortSignal
): Promise<CodeGenSession[]> {
  const qs = planId ? `?plan_id=${encodeURIComponent(planId)}` : '';
  return requestJson<CodeGenSession[]>(
    `/api/codegen/sessions${qs}`,
    token,
    { signal }
  );
}

export function updateGeneratedFile(
  token: string,
  sessionId: string,
  path: string,
  payload: { content?: string; new_path?: string }
): Promise<CodeGenSession> {
  return requestJson<CodeGenSession>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}/files?path=${encodeURIComponent(path)}`,
    token,
    {
      method: 'PUT',
      body: JSON.stringify(payload),
    }
  );
}

export function deleteGeneratedFile(
  token: string,
  sessionId: string,
  path: string
): Promise<CodeGenSession> {
  return requestJson<CodeGenSession>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}/files?path=${encodeURIComponent(path)}`,
    token,
    { method: 'DELETE' }
  );
}

export function approveCodeGenSession(
  token: string,
  sessionId: string
): Promise<CodeGenSession> {
  return requestJson<CodeGenSession>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}/approve`,
    token,
    { method: 'POST' }
  );
}

export function deleteCodeGenSession(
  token: string,
  sessionId: string
): Promise<void> {
  return requestJson<void>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}`,
    token,
    { method: 'DELETE' }
  );
}

export function downloadApprovedZip(
  token: string,
  sessionId: string
): Promise<Blob> {
  return requestBlob(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}/download`,
    token
  );
}
