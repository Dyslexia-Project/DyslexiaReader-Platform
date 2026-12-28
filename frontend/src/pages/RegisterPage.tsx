import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export function RegisterPage() {
  const { isAuthenticated, user, login, logout } = useAuth();
  const navigate = useNavigate();

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [offlineFallbackReady, setOfflineFallbackReady] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setOfflineFallbackReady(false);
    setLoading(true);

    try {
      const res = await fetch('/api/v1/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim(),
          email: email.trim(),
          password,
          deviceName: 'Web Browser — Platform Studio',
          platform: 'Web Browser',
        }),
      });

      if (res.status === 409) {
        setError('An account with this email already exists. Try signing in instead.');
        return;
      }
      if (res.status === 400 || res.status === 422) {
        setError('Please enter a valid name, email address, and password (at least 6 characters).');
        return;
      }
      if (res.status === 404 || res.status >= 500) {
        setOfflineFallbackReady(true);
        setError(
          'Registration service is currently unavailable. You can continue with a local demo preview session below.',
        );
        return;
      }
      if (!res.ok) {
        setError(`Registration failed (HTTP ${res.status}). Please try again.`);
        return;
      }

      const data = (await res.json()) as {
        accessToken?: string;
        token?: string;
        refreshToken?: string;
        deviceId?: string | null;
        id?: string;
      };
      const jwt = data.accessToken ?? data.token;
      if (!jwt) {
        setError('Registration succeeded, but no access token was returned. Please sign in.');
        return;
      }

      login(
        jwt,
        {
          id: data.id ?? `user-${Date.now()}`,
          email: email.trim(),
          name: name.trim() || email.trim().split('@')[0],
        },
        {
          refreshToken: data.refreshToken ?? null,
          deviceId: data.deviceId ?? null,
        },
      );
      navigate('/account');
    } catch {
      setOfflineFallbackReady(true);
      setError(
        'Registration service is currently unreachable. You can continue with a local demo preview session below.',
      );
    } finally {
      setLoading(false);
    }
  };

  const handleContinueOfflineDemo = () => {
    const trimmedEmail = email.trim() || 'student@dyslexiareader.app';
    const trimmedName = name.trim() || trimmedEmail.split('@')[0];
    login(`mock-jwt-${Date.now()}`, {
      id: `demo-${Date.now()}`,
      email: trimmedEmail,
      name: trimmedName,
    });
    navigate('/account');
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
          You are currently signed in as <strong>{user?.name}</strong> ({user?.email}).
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
        Create Account
      </h1>
      <p style={{ color: '#475569', fontSize: '14px', marginBottom: '16px' }}>
        Register to save custom typography profiles and link your Desktop Reader.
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
            htmlFor="reg-name"
            style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px', color: '#0F172A' }}
          >
            Full Name
          </label>
          <input
            id="reg-name"
            type="text"
            required
            autoComplete="name"
            placeholder="Alex Rivera"
            value={name}
            onChange={(e) => setName(e.target.value)}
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
            htmlFor="reg-email"
            style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px', color: '#0F172A' }}
          >
            Email
          </label>
          <input
            id="reg-email"
            type="email"
            required
            autoComplete="email"
            placeholder="alex@example.com"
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
            htmlFor="reg-password"
            style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px', color: '#0F172A' }}
          >
            Password
          </label>
          <input
            id="reg-password"
            type="password"
            required
            minLength={6}
            autoComplete="new-password"
            placeholder="At least 6 characters"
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
          {loading ? 'Creating account...' : 'Create Account'}
        </button>
      </form>

      {offlineFallbackReady && (
        <button
          type="button"
          onClick={handleContinueOfflineDemo}
          style={{
            marginTop: '12px',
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
          Continue with Local Demo Session
        </button>
      )}

      <p style={{ marginTop: '16px', fontSize: '13px', textAlign: 'center', color: '#475569' }}>
        Already have an account?{' '}
        <Link to="/login" style={{ color: '#155EEF', fontWeight: 600 }}>
          Sign in
        </Link>
      </p>
    </div>
  );
}
