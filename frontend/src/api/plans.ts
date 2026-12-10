import { UnauthorizedError } from './projects';
import type {
  PlanGenerateRequest,
  PlanGenerateResponse,
  PlanSaveRequest,
  PlanSections,
  ProjectComplexity,
  SavedPlan,
} from '../types/plan';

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

async function requestPlanJson<T>(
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

export function generatePlan(
  token: string,
  payload: PlanGenerateRequest
): Promise<PlanGenerateResponse> {
  return requestPlanJson<PlanGenerateResponse>('/api/plans/generate', token, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function savePlan(
  token: string,
  payload: PlanSaveRequest
): Promise<SavedPlan> {
  return requestPlanJson<SavedPlan>('/api/plans', token, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listPlans(
  token: string,
  projectId?: string | null,
  signal?: AbortSignal
): Promise<SavedPlan[]> {
  const qs = projectId
    ? `?project_id=${encodeURIComponent(projectId)}`
    : '';
  return requestPlanJson<SavedPlan[]>(`/api/plans${qs}`, token, { signal });
}

export function updatePlan(
  token: string,
  planId: string,
  payload: {
    idea?: string;
    description?: string;
    complexity?: ProjectComplexity;
    plan?: PlanSections;
  }
): Promise<SavedPlan> {
  return requestPlanJson<SavedPlan>(
    `/api/plans/${encodeURIComponent(planId)}`,
    token,
    {
      method: 'PUT',
      body: JSON.stringify(payload),
    }
  );
}

export function deletePlan(token: string, planId: string): Promise<void> {
  return requestPlanJson<void>(
    `/api/plans/${encodeURIComponent(planId)}`,
    token,
    { method: 'DELETE' }
  );
}
