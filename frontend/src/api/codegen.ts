import { UnauthorizedError } from './projects';
import type { CodeGenRequest, CodeGenSession } from '../types/codegen';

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

async function requestCodeGenJson<T>(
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

export function generateCode(
  token: string,
  payload: CodeGenRequest
): Promise<CodeGenSession> {
  return requestCodeGenJson<CodeGenSession>('/api/codegen/generate', token, {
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
  return requestCodeGenJson<CodeGenSession[]>(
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
  return requestCodeGenJson<CodeGenSession>(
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
  return requestCodeGenJson<CodeGenSession>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}/files?path=${encodeURIComponent(path)}`,
    token,
    { method: 'DELETE' }
  );
}

export function approveCodeGenSession(
  token: string,
  sessionId: string
): Promise<CodeGenSession> {
  return requestCodeGenJson<CodeGenSession>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}/approve`,
    token,
    { method: 'POST' }
  );
}

export function deleteCodeGenSession(
  token: string,
  sessionId: string
): Promise<void> {
  return requestCodeGenJson<void>(
    `/api/codegen/sessions/${encodeURIComponent(sessionId)}`,
    token,
    { method: 'DELETE' }
  );
}

export async function downloadApprovedZip(
  token: string,
  sessionId: string
): Promise<Blob> {
  const response = await fetch(
    `${API_BASE_URL}/api/codegen/sessions/${encodeURIComponent(sessionId)}/download`,
    {
      method: 'GET',
      headers: {
        Authorization: `Bearer ${token}`,
      },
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
