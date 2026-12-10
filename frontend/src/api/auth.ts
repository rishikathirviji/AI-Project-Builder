import { requestJson } from './http';
import type {
  AuthCredentials,
  AuthTokenResponse,
  AuthUser,
} from '../types/auth';

export function localRegister(
  credentials: AuthCredentials
): Promise<AuthTokenResponse> {
  return requestJson<AuthTokenResponse>('/api/auth/register', undefined, {
    method: 'POST',
    body: JSON.stringify(credentials),
  });
}

export function localLogin(
  credentials: AuthCredentials
): Promise<AuthTokenResponse> {
  return requestJson<AuthTokenResponse>('/api/auth/login', undefined, {
    method: 'POST',
    body: JSON.stringify(credentials),
  });
}

export function fetchCurrentUser(token: string): Promise<AuthUser> {
  return requestJson<AuthUser>('/api/auth/me', token, { method: 'GET' });
}
