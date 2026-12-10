import { requestJson } from './http';
import type { HealthResponse } from '../types/health';

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health', undefined, { signal });
}
