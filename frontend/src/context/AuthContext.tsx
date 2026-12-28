import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';

interface User {
  id: string;
  email: string;
  name: string;
}

interface SessionMetadata {
  refreshToken?: string | null;
  deviceId?: string | null;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  refreshToken: string | null;
  deviceId: string | null;
  isAuthenticated: boolean;
  login: (token: string, user: User, meta?: SessionMetadata) => void;
  refreshSession: () => Promise<string | null>;
  loginDemo: () => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function readStoredAuth(): {
  token: string | null;
  refreshToken: string | null;
  deviceId: string | null;
  user: User | null;
} {
  try {
    const token = localStorage.getItem('auth_token');
    const savedUser = localStorage.getItem('auth_user');
    const refreshToken = localStorage.getItem('auth_refresh_token');
    const deviceId = localStorage.getItem('auth_device_id');
    if (!token || !savedUser) {
      return { token: null, refreshToken: null, deviceId: null, user: null };
    }
    const parsed = JSON.parse(savedUser) as Partial<User> | null;
    if (
      !parsed ||
      typeof parsed.id !== 'string' ||
      typeof parsed.email !== 'string' ||
      typeof parsed.name !== 'string'
    ) {
      localStorage.removeItem('auth_token');
      localStorage.removeItem('auth_user');
      localStorage.removeItem('auth_refresh_token');
      localStorage.removeItem('auth_device_id');
      return { token: null, refreshToken: null, deviceId: null, user: null };
    }
    return {
      token,
      refreshToken,
      deviceId,
      user: { id: parsed.id, email: parsed.email, name: parsed.name },
    };
  } catch {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('auth_user');
    localStorage.removeItem('auth_refresh_token');
    localStorage.removeItem('auth_device_id');
    return { token: null, refreshToken: null, deviceId: null, user: null };
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [initial] = useState(readStoredAuth);
  const [token, setToken] = useState<string | null>(initial.token);
  const [refreshToken, setRefreshToken] = useState<string | null>(initial.refreshToken);
  const [deviceId, setDeviceId] = useState<string | null>(initial.deviceId);
  const [user, setUser] = useState<User | null>(initial.user);

  const login = useCallback((newToken: string, newUser: User, meta?: SessionMetadata) => {
    const nextRefresh = meta?.refreshToken ?? null;
    const nextDevice = meta?.deviceId ?? null;
    setToken(newToken);
    setRefreshToken(nextRefresh);
    setDeviceId(nextDevice);
    setUser(newUser);
    try {
      localStorage.setItem('auth_token', newToken);
      localStorage.setItem('auth_user', JSON.stringify(newUser));
      if (nextRefresh) {
        localStorage.setItem('auth_refresh_token', nextRefresh);
      } else {
        localStorage.removeItem('auth_refresh_token');
      }
      if (nextDevice) {
        localStorage.setItem('auth_device_id', nextDevice);
      } else {
        localStorage.removeItem('auth_device_id');
      }
    } catch {
      // Ignore storage errors in private/restricted browser modes.
    }
  }, []);

  const clearLocalSession = useCallback(() => {
    setToken(null);
    setRefreshToken(null);
    setDeviceId(null);
    setUser(null);
    try {
      localStorage.removeItem('auth_token');
      localStorage.removeItem('auth_user');
      localStorage.removeItem('auth_refresh_token');
      localStorage.removeItem('auth_device_id');
    } catch {
      // Ignore storage errors.
    }
  }, []);

  const refreshSession = useCallback(async (): Promise<string | null> => {
    if (!refreshToken) {
      return null;
    }
    try {
      const res = await fetch('/api/v1/auth/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refreshToken }),
      });
      if (!res.ok) {
        if (res.status === 401) {
          clearLocalSession();
        }
        return null;
      }
      const data = (await res.json()) as {
        accessToken?: string;
        refreshToken?: string;
        deviceId?: string | null;
        user?: { id?: string; email?: string; name?: string };
      };
      if (!data.accessToken) {
        return null;
      }
      const nextUser: User = {
        id: data.user?.id ?? user?.id ?? 'user-1',
        email: data.user?.email ?? user?.email ?? '',
        name: data.user?.name ?? user?.name ?? 'User',
      };
      login(data.accessToken, nextUser, {
        refreshToken: data.refreshToken ?? refreshToken,
        deviceId: data.deviceId ?? deviceId,
      });
      return data.accessToken;
    } catch {
      return null;
    }
  }, [clearLocalSession, deviceId, login, refreshToken, user]);

  const loginDemo = useCallback(() => {
    login('mock-jwt-token-sprint3', {
      id: 'demo-user-1',
      email: 'student@dyslexiareader.app',
      name: 'Demo Student',
    });
  }, [login]);

  const logout = useCallback(() => {
    const tokenToRevoke = refreshToken;
    clearLocalSession();
    if (tokenToRevoke) {
      void fetch('/api/v1/auth/logout', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refreshToken: tokenToRevoke }),
      }).catch(() => {});
    }
  }, [clearLocalSession, refreshToken]);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        refreshToken,
        deviceId,
        isAuthenticated: Boolean(token && user),
        login,
        refreshSession,
        loginDemo,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
