import { useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export function LoginPage() {
  const { login, loginDemo } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('student@dyslexiareader.app');
  const [password, setPassword] = useState('password123');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const redirectTo = (location.state as { from?: string } | null)?.from || '/account';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      const res = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });

      if (!res.ok) {
        throw new Error(`Backend returned ${res.status}`);
      }

      const data = (await res.json()) as {
        accessToken?: string;
        token?: string;
        user?: { id?: string; email?: string; name?: string };
      };

      const jwt = data.accessToken ?? data.token ?? 'mock-jwt-token';
      login(jwt, {
        id: data.user?.id ?? 'user-1',
        email: data.user?.email ?? email,
        name: data.user?.name ?? email.split('@')[0],
      });
      navigate(redirectTo, { replace: true });
    } catch {
      setError(
        'Auth endpoint (/api/v1/auth/login) is offline while Task #67 merges. Use "Continue with Demo Account" below.',
      );
    } finally {
      setLoading(false);
    }
  };

  const handleDemo = () => {
    loginDemo();
    navigate(redirectTo, { replace: true });
  };

  return (
    <div style={{ maxWidth: '420px', margin: '40px auto', padding: '24px', border: '1px solid #E2E8F0', borderRadius: '10px', fontFamily: 'system-ui, sans-serif' }}>
      <h2 style={{ marginTop: 0 }}>Sign In</h2>
      <p style={{ color: '#475569', fontSize: '14px' }}>
        Sync your reading profile across Web and Desktop, manage devices, and track OCR/TTS quotas.
      </p>

      {error && (
        <div style={{ padding: '10px', marginBottom: '14px', borderRadius: '6px', backgroundColor: '#FEF3C7', color: '#92400E', fontSize: '13px' }}>
          {error}
        </div>
      )}

      <form onSubmit={(e) => void handleSubmit(e)} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div>
          <label htmlFor="login-email" style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px' }}>
            Email
          </label>
          <input
            id="login-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            style={{ width: '100%', padding: '9px 10px', borderRadius: '6px', border: '1px solid #CBD5E1', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label htmlFor="login-password" style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px' }}>
            Password
          </label>
          <input
            id="login-password"
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            style={{ width: '100%', padding: '9px 10px', borderRadius: '6px', border: '1px solid #CBD5E1', boxSizing: 'border-box' }}
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          style={{ padding: '10px', borderRadius: '6px', border: 'none', backgroundColor: '#155EEF', color: '#FFFFFF', fontWeight: 700, cursor: 'pointer' }}
        >
          {loading ? 'Signing in...' : 'Sign In'}
        </button>
      </form>

      <hr style={{ margin: '18px 0', border: 'none', borderTop: '1px solid #E2E8F0' }} />

      <button
        type="button"
        onClick={handleDemo}
        style={{ width: '100%', padding: '10px', borderRadius: '6px', border: '1px solid #0E9F6E', backgroundColor: '#ECFDF5', color: '#065F46', fontWeight: 700, cursor: 'pointer' }}
      >
        Continue with Demo Account (Offline Mock)
      </button>

      <p style={{ marginTop: '16px', fontSize: '13px', textAlign: 'center', color: '#475569' }}>
        Don&apos;t have an account? <Link to="/register">Create one</Link>
      </p>
    </div>
  );
}