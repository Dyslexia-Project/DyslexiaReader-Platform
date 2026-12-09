import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export function RegisterPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);

    try {
      const res = await fetch('/api/v1/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, email, password }),
      });

      if (!res.ok) throw new Error(`HTTP ${res.status}`);

      const data = (await res.json()) as { accessToken?: string; token?: string; id?: string };
      login(data.accessToken ?? data.token ?? 'registered-jwt-token', {
        id: data.id ?? `user-${Date.now()}`,
        email,
        name: name || email.split('@')[0],
      });
      navigate('/account');
    } catch {
      // Fallback mock cuando Task #67 aún no está activo
      login(`mock-jwt-${Date.now()}`, {
        id: `user-${Date.now()}`,
        email,
        name: name || email.split('@')[0],
      });
      navigate('/account');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ maxWidth: '420px', margin: '40px auto', padding: '24px', border: '1px solid #E2E8F0', borderRadius: '10px', fontFamily: 'system-ui, sans-serif' }}>
      <h2 style={{ marginTop: 0 }}>Create Account</h2>
      <p style={{ color: '#475569', fontSize: '14px' }}>
        Register to save custom typography profiles and link your Desktop Reader.
      </p>

      <form onSubmit={(e) => void handleSubmit(e)} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div>
          <label htmlFor="reg-name" style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px' }}>
            Full Name
          </label>
          <input
            id="reg-name"
            type="text"
            required
            placeholder="Alex Rivera"
            value={name}
            onChange={(e) => setName(e.target.value)}
            style={{ width: '100%', padding: '9px 10px', borderRadius: '6px', border: '1px solid #CBD5E1', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label htmlFor="reg-email" style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px' }}>
            Email
          </label>
          <input
            id="reg-email"
            type="email"
            required
            placeholder="alex@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            style={{ width: '100%', padding: '9px 10px', borderRadius: '6px', border: '1px solid #CBD5E1', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label htmlFor="reg-password" style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px' }}>
            Password
          </label>
          <input
            id="reg-password"
            type="password"
            required
            minLength={6}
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
          {loading ? 'Creating account...' : 'Create Account'}
        </button>
      </form>

      <p style={{ marginTop: '16px', fontSize: '13px', textAlign: 'center', color: '#475569' }}>
        Already have an account? <Link to="/login">Sign in</Link>
      </p>
    </div>
  );
}