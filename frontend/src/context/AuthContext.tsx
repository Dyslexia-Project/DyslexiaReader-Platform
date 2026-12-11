import { createContext, useContext, useState, type ReactNode } from 'react';

interface User {
  id: string;
  email: string;
  name: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  login: (token: string, user: User) => void;
  loginDemo: () => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function readStoredAuth(): { token: string | null; user: User | null } {
  try {
    const token = localStorage.getItem('auth_token');
    const savedUser = localStorage.getItem('auth_user');
    if (!token || !savedUser) {
      return { token: null, user: null };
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
      return { token: null, user: null };
    }
    return {
      token,
      user: { id: parsed.id, email: parsed.email, name: parsed.name },
    };
  } catch {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('auth_user');
    return { token: null, user: null };
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [initial] = useState(readStoredAuth);
  const [token, setToken] = useState<string | null>(initial.token);
  const [user, setUser] = useState<User | null>(initial.user);

  const login = (newToken: string, newUser: User) => {
    setToken(newToken);
    setUser(newUser);
    try {
      localStorage.setItem('auth_token', newToken);
      localStorage.setItem('auth_user', JSON.stringify(newUser));
    } catch {
      // Ignore storage errors in private/restricted browser modes.
    }
  };

  const loginDemo = () => {
    login('mock-jwt-token-sprint3', {
      id: 'demo-user-1',
      email: 'student@dyslexiareader.app',
      name: 'Demo Student',
    });
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    try {
      localStorage.removeItem('auth_token');
      localStorage.removeItem('auth_user');
    } catch {
      // Ignore storage errors.
    }
  };

  return (
    <AuthContext.Provider
      value={{ user, token, isAuthenticated: Boolean(token && user), login, loginDemo, logout }}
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
