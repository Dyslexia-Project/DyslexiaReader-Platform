import { useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

function sanitizeRedirectPath(candidate: unknown): string {
  if (typeof candidate === 'string' && candidate.startsWith('/') && !candidate.startsWith('//')) {
    return candidate;
  }
  return '/account';
}

export function LoginPage() {
  const { isAuthenticated, user, login, loginDemo, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const redirectTo = sanitizeRedirectPath((location.state as { from?: unknown } | null)?.from);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      const res = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: email.trim(),
          password,
          deviceName: 'Web Browser — Platform Studio',
          platform: 'Web Browser',
        }),
      });

      if (res.status === 401 || res.status === 403) {
        setError('Invalid email or password. Please check your credentials and try again.');
        return;
      }

      if (res.status === 404 || res.status >= 500) {
        setError(
          'Authentication service is currently unavailable. Use "Continue with Demo Account" below to preview account features.',
        );
        return;
      }

      if (!res.ok) {
        setError(`Sign-in failed (HTTP ${res.status}). Please try again.`);
        return;
      }

      const data = (await res.json()) as {
        accessToken?: string;
        token?: string;
        refreshToken?: string;
        deviceId?: string | null;
        user?: { id?: string; email?: string; name?: string };
      };

      const jwt = data.accessToken ?? data.token;
      if (!jwt) {
        setError('Authentication response did not include an access token.');
        return;
      }

      login(
        jwt,
        {
          id: data.user?.id ?? 'user-1',
          email: data.user?.email ?? email.trim(),
          name: data.user?.name ?? email.trim().split('@')[0],
        },
        {
          refreshToken: data.refreshToken ?? null,
          deviceId: data.deviceId ?? null,
        },
      );
      navigate(redirectTo, { replace: true });
    } catch {
      setError(
        'Authentication service is currently unreachable. Use "Continue with Demo Account" below to preview account features.',
      );
    } finally {
      setLoading(false);
    }
  };

  const handleDemo = () => {
    loginDemo();
    navigate(redirectTo, { replace: true });
  };

  if (isAuthenticated) {
    return (
      <div
        style={{
          maxWidth: '440px',
          margin: '40px auto',
          padding: '24px',
          border: '1px solid #CBD5E1',
          borderRadius: '10px',
          backgroundColor: '#FFFFFF',
          color: '#0F172A',
          fontFamily: 'system-ui, sans-serif',
        }}
      >
        <h2 style={{ marginTop: 0, color: '#0F172A' }}>Already Signed In</h2>
        <p style={{ color: '#475569', fontSize: '14px', marginBottom: '16px' }}>
          Signed in as <strong>{user?.name}</strong> ({user?.email}).
        </p>
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <Link
            to="/account"
            style={{
              padding: '9px 16px',
              borderRadius: '6px',
              backgroundColor: '#155EEF',
              color: '#FFFFFF',
              textDecoration: 'none',
              fontWeight: 600,
              fontSize: '14px',
            }}
          >
            Go to Devices &amp; Quota
          </Link>
          <button
            type="button"
            onClick={logout}
            style={{
              padding: '9px 16px',
              borderRadius: '6px',
              border: '1px solid #CBD5E1',
              backgroundColor: '#F8FAFC',
              color: '#0F172A',
              fontWeight: 600,
              fontSize: '14px',
              cursor: 'pointer',
            }}
          >
            Sign Out
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      style={{
        maxWidth: '440px',
        margin: '40px auto',
        padding: '24px',
        border: '1px solid #CBD5E1',
        borderRadius: '10px',
        backgroundColor: '#FFFFFF',
        color: '#0F172A',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <h1 style={{ marginTop: 0, marginBottom: '8px', fontSize: '24px', color: '#0F172A' }}>
        Sign In
      </h1>
      <p style={{ color: '#475569', fontSize: '14px', marginBottom: '16px' }}>
        Sync your reading profile across Web and Desktop, manage devices, and track OCR/TTS quotas.
      </p>

      {error && (
        <div
          role="alert"
          style={{
            padding: '10px 12px',
            marginBottom: '14px',
            borderRadius: '6px',
            backgroundColor: '#FEF3C7',
            border: '1px solid #FDE68A',
            color: '#92400E',
            fontSize: '13px',
          }}
        >
          {error}
        </div>
      )}

      <form
        onSubmit={(e) => void handleSubmit(e)}
        style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}
      >
        <div>
          <label
            htmlFor="login-email"
            style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px', color: '#0F172A' }}
          >
            Email
          </label>
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            placeholder="student@dyslexiareader.app"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            style={{
              width: '100%',
              padding: '9px 10px',
              borderRadius: '6px',
              border: '1px solid #CBD5E1',
              backgroundColor: '#FFFFFF',
              color: '#0F172A',
              boxSizing: 'border-box',
            }}
          />
        </div>

        <div>
          <label
            htmlFor="login-password"
            style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px', color: '#0F172A' }}
          >
            Password
          </label>
          <input
            id="login-password"
            type="password"
            required
            autoComplete="current-password"
            placeholder="Enter your password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            style={{
              width: '100%',
              padding: '9px 10px',
              borderRadius: '6px',
              border: '1px solid #CBD5E1',
              backgroundColor: '#FFFFFF',
              color: '#0F172A',
              boxSizing: 'border-box',
            }}
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          style={{
            padding: '10px',
            borderRadius: '6px',
            border: 'none',
            backgroundColor: loading ? '#94A3B8' : '#155EEF',
            color: '#FFFFFF',
            fontWeight: 700,
            cursor: loading ? 'not-allowed' : 'pointer',
          }}
        >
          {loading ? 'Signing in...' : 'Sign In'}
        </button>
      </form>

      <hr style={{ margin: '18px 0', border: 'none', borderTop: '1px solid #E2E8F0' }} />

      <button
        type="button"
        onClick={handleDemo}
        style={{
          width: '100%',
          padding: '10px',
          borderRadius: '6px',
          border: '1px solid #0E9F6E',
          backgroundColor: '#ECFDF5',
          color: '#065F46',
          fontWeight: 700,
          cursor: 'pointer',
        }}
      >
        Continue with Demo Account (Offline Preview)
      </button>

      <p style={{ marginTop: '16px', fontSize: '13px', textAlign: 'center', color: '#475569' }}>
        Don&apos;t have an account?{' '}
        <Link to="/register" style={{ color: '#155EEF', fontWeight: 600 }}>
          Create one
        </Link>
      </p>
    </div>
  );
}
