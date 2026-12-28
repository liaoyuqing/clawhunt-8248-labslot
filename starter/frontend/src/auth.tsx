import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { ApiError, api, setUnauthorizedHandler } from './api';
import type { User } from './types';
import { errorMessage } from './utilities';

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  bootstrapError: string | null;
  login: (username: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        const me = await api<User>('/api/me', { redirectOn401: false });
        if (alive) setUser(me);
      } catch (error) {
        if (alive && !(error instanceof ApiError && error.status === 401)) {
          setBootstrapError(errorMessage(error));
        }
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const login = useCallback(async (username: string, password: string): Promise<User> => {
    const response = await api<unknown>('/api/auth/login', {
      method: 'POST',
      json: { username, password },
      redirectOn401: false,
    });
    const rawUser =
      response && typeof response === 'object' && 'user' in response
        ? (response as { user?: unknown }).user
        : response;
    if (!rawUser || typeof rawUser !== 'object') throw new Error('登录响应缺少用户信息');
    const candidate = rawUser as User;
    const normalized: User = {
      ...candidate,
      id: Number(candidate.id),
      username: String(candidate.username ?? username),
    };
    if (!Number.isFinite(normalized.id)) throw new Error('登录响应缺少用户信息');
    let merged = normalized;
    try {
      const me = await api<User>('/api/me', { redirectOn401: false });
      if (me && typeof me === 'object') merged = { ...normalized, ...me };
    } catch {
      // 登录响应已包含用户信息时，忽略补充查询失败。
    }
    setUser(merged);
    setBootstrapError(null);
    return merged;
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    try {
      await api<unknown>('/api/auth/logout', { method: 'POST' });
      setUser(null);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setUser(null);
        return;
      }
      throw error;
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, loading, bootstrapError, login, logout }),
    [user, loading, bootstrapError, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
}
