import { requestJson } from './http';
import type {
  PlanGenerateRequest,
  PlanGenerateResponse,
  PlanSaveRequest,
  PlanSections,
  ProjectComplexity,
  SavedPlan,
} from '../types/plan';

export function generatePlan(
  token: string,
  payload: PlanGenerateRequest
): Promise<PlanGenerateResponse> {
  return requestJson<PlanGenerateResponse>('/api/plans/generate', token, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function savePlan(
  token: string,
  payload: PlanSaveRequest
): Promise<SavedPlan> {
  return requestJson<SavedPlan>('/api/plans', token, {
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
  return requestJson<SavedPlan[]>(`/api/plans${qs}`, token, { signal });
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
  return requestJson<SavedPlan>(
    `/api/plans/${encodeURIComponent(planId)}`,
    token,
    {
      method: 'PUT',
      body: JSON.stringify(payload),
    }
  );
}

export function deletePlan(token: string, planId: string): Promise<void> {
  return requestJson<void>(
    `/api/plans/${encodeURIComponent(planId)}`,
    token,
    { method: 'DELETE' }
  );
}
