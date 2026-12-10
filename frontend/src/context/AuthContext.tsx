import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import { fetchCurrentUser, localLogin, localRegister } from '../api/auth';
import { isSupabaseConfigured, supabase } from '../lib/supabase';
import type {
  AuthCredentials,
  AuthProvider as AuthMode,
  AuthUser,
} from '../types/auth';

const LOCAL_TOKEN_STORAGE_KEY = 'ai-project-builder-access-token';

interface AuthContextValue {
  user: AuthUser | null;
  accessToken: string | null;
  loading: boolean;
  authMode: AuthMode;
  login: (credentials: AuthCredentials) => Promise<void>;
  register: (credentials: AuthCredentials) => Promise<{
    needsEmailConfirmation: boolean;
  }>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const authMode: AuthMode = isSupabaseConfigured ? 'supabase' : 'local';

  useEffect(() => {
    let active = true;

    if (isSupabaseConfigured && supabase) {
      void supabase.auth.getSession().then(({ data }) => {
        if (!active) return;
        const session = data.session;
        if (session?.user) {
          setAccessToken(session.access_token);
          setUser({
            id: session.user.id,
            email: session.user.email ?? null,
            auth_provider: 'supabase',
          });
        } else {
          setAccessToken(null);
          setUser(null);
        }
        setLoading(false);
      });

      const {
        data: { subscription },
      } = supabase.auth.onAuthStateChange((_event, session) => {
        if (!active) return;
        if (session?.user) {
          setAccessToken(session.access_token);
          setUser({
            id: session.user.id,
            email: session.user.email ?? null,
            auth_provider: 'supabase',
          });
        } else {
          setAccessToken(null);
          setUser(null);
        }
        setLoading(false);
      });

      return () => {
        active = false;
        subscription.unsubscribe();
      };
    }

    // Local development session restoration
    const storedToken = window.localStorage.getItem(LOCAL_TOKEN_STORAGE_KEY);
    if (!storedToken) {
      setLoading(false);
      return () => {
        active = false;
      };
    }

    void fetchCurrentUser(storedToken)
      .then((profile) => {
        if (!active) return;
        setAccessToken(storedToken);
        setUser(profile);
      })
      .catch(() => {
        if (!active) return;
        window.localStorage.removeItem(LOCAL_TOKEN_STORAGE_KEY);
        setAccessToken(null);
        setUser(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (credentials: AuthCredentials) => {
    if (isSupabaseConfigured && supabase) {
      const { data, error } = await supabase.auth.signInWithPassword({
        email: credentials.email.trim(),
        password: credentials.password,
      });
      if (error) {
        throw new Error(error.message);
      }
      if (!data.session?.user) {
        throw new Error('Unable to establish authentication session');
      }
      setAccessToken(data.session.access_token);
      setUser({
        id: data.session.user.id,
        email: data.session.user.email ?? null,
        auth_provider: 'supabase',
      });
      return;
    }

    const result = await localLogin(credentials);
    window.localStorage.setItem(LOCAL_TOKEN_STORAGE_KEY, result.access_token);
    setAccessToken(result.access_token);
    setUser(result.user);
  }, []);

  const register = useCallback(async (credentials: AuthCredentials) => {
    if (isSupabaseConfigured && supabase) {
      const { data, error } = await supabase.auth.signUp({
        email: credentials.email.trim(),
        password: credentials.password,
      });
      if (error) {
        throw new Error(error.message);
      }
      if (data.session?.user) {
        setAccessToken(data.session.access_token);
        setUser({
          id: data.session.user.id,
          email: data.session.user.email ?? null,
          auth_provider: 'supabase',
        });
        return { needsEmailConfirmation: false };
      }
      return { needsEmailConfirmation: true };
    }

    const result = await localRegister(credentials);
    window.localStorage.setItem(LOCAL_TOKEN_STORAGE_KEY, result.access_token);
    setAccessToken(result.access_token);
    setUser(result.user);
    return { needsEmailConfirmation: false };
  }, []);

  const logout = useCallback(async () => {
    if (isSupabaseConfigured && supabase) {
      await supabase.auth.signOut();
    } else {
      window.localStorage.removeItem(LOCAL_TOKEN_STORAGE_KEY);
    }
    setAccessToken(null);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{ user, accessToken, loading, authMode, login, register, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}
