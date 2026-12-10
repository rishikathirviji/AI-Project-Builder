export type AuthProvider = 'supabase' | 'local';

export interface AuthUser {
  id: string;
  email: string | null;
  auth_provider: AuthProvider;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: 'bearer';
  user: AuthUser;
}

export interface AuthCredentials {
  email: string;
  password: string;
}
