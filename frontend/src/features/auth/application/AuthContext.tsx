import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { ApiError } from '../../../shared/api/ApiError';
import { onUnauthorized } from '../../../shared/api/authEvents';
import { getCurrentOperator, loginOperator, logoutOperator } from '../infrastructure/authApi';

type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated';

export interface AuthContextValue {
  operator: string | null;
  status: AuthStatus;
  checkError: string | null;
  retryCheck: () => void;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [operator, setOperator] = useState<string | null>(null);
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [checkError, setCheckError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setCheckError(null);
    setStatus('loading');
    getCurrentOperator()
      .then((session) => {
        if (!active) return;
        setOperator(session.username);
        setStatus('authenticated');
      })
      .catch((error: unknown) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401) {
          setOperator(null);
          setStatus('unauthenticated');
          return;
        }
        setCheckError(error instanceof Error ? error.message : 'Unable to verify session.');
        setStatus('unauthenticated');
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  useEffect(() => {
    return onUnauthorized(() => {
      setOperator(null);
      setCheckError(null);
      setStatus('unauthenticated');
    });
  }, []);

  const retryCheck = useCallback(() => {
    setAttempt((value) => value + 1);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const session = await loginOperator(username, password);
    setOperator(session.username);
    setCheckError(null);
    setStatus('authenticated');
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutOperator();
    } catch (error: unknown) {
      if (!(error instanceof ApiError && error.status === 401)) {
        throw error;
      }
    } finally {
      setOperator(null);
      setCheckError(null);
      setStatus('unauthenticated');
    }
  }, []);

  return (
    <AuthContext.Provider value={{ operator, status, checkError, retryCheck, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used within AuthProvider.');
  return value;
}

export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}
