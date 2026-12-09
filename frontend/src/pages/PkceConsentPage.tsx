import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export function PkceConsentPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { isAuthenticated, user, token, loginDemo } = useAuth();
  const [issuedCode, setIssuedCode] = useState<string>('');

  const clientId = searchParams.get('client_id') || 'dyslexia-reader-desktop-cpp';
  const redirectUri = searchParams.get('redirect_uri') || '';
  const state = searchParams.get('state') || '';
  const codeChallenge = searchParams.get('code_challenge') || 'demo-pkce-challenge';

  const handleAuthorize = async () => {
    let authCode = `pkce_${Math.random().toString(36).substring(2, 12).toUpperCase()}`;

    try {
      const res = await fetch('/api/v1/oauth/authorize', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          clientId,
          redirectUri,
          codeChallenge,
          codeChallengeMethod: 'S256',
          state,
        }),
      });
      if (res.ok) {
        const data = (await res.json()) as { code?: string };
        if (data.code) authCode = data.code;
      }
    } catch {
      // Fallback mock PKCE code si el backend aún no está disponible
    }

    if (redirectUri) {
      const url = new URL(redirectUri);
      url.searchParams.set('code', authCode);
      if (state) url.searchParams.set('state', state);
      window.location.href = url.toString();
      return;
    }

    setIssuedCode(authCode);
  };

  const handleDeny = () => {
    if (redirectUri) {
      const url = new URL(redirectUri);
      url.searchParams.set('error', 'access_denied');
      if (state) url.searchParams.set('state', state);
      window.location.href = url.toString();
      return;
    }
    navigate('/playground');
  };

  return (
    <div style={{ maxWidth: '480px', margin: '40px auto', padding: '24px', border: '1px solid #CBD5E1', borderRadius: '10px', fontFamily: 'system-ui, sans-serif', backgroundColor: '#FFFFFF' }}>
      <span style={{ fontSize: '12px', fontWeight: 700, padding: '3px 8px', borderRadius: '999px', backgroundColor: '#E0E7FF', color: '#1E3A8A' }}>
        OAuth 2.0 + PKCE Authorization
      </span>
      <h2 style={{ marginTop: '10px', marginBottom: '6px' }}>Authorize Desktop Application</h2>
      <p style={{ color: '#475569', fontSize: '14px', marginTop: 0 }}>
        <strong>{clientId}</strong> is requesting permission to connect to your DyslexiaReader account.
      </p>

      <div style={{ padding: '12px', borderRadius: '8px', backgroundColor: '#F8FAFC', border: '1px solid #E2E8F0', fontSize: '13px', marginBottom: '16px' }}>
        <div style={{ fontWeight: 700, marginBottom: '6px' }}>Requested Permissions:</div>
        <ul style={{ margin: 0, paddingLeft: '18px', color: '#334155', lineHeight: 1.6 }}>
          <li>Sync reading profile settings (font, spacing, colors, aids)</li>
          <li>Use monthly Cloud TTS &amp; OCR quota from your account</li>
          <li>Register this computer in Connected Devices</li>
        </ul>
      </div>

      {!isAuthenticated ? (
        <div style={{ padding: '14px', borderRadius: '8px', backgroundColor: '#FFFBEB', border: '1px solid #FDE68A', marginBottom: '14px' }}>
          <p style={{ margin: '0 0 10px 0', fontSize: '13px', color: '#92400E' }}>
            You need to be signed in before authorizing the Desktop app.
          </p>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              onClick={() => navigate('/login', { state: { from: `/oauth/consent?${searchParams.toString()}` } })}
              style={{ flex: 1, padding: '8px', borderRadius: '6px', border: 'none', backgroundColor: '#155EEF', color: '#FFFFFF', fontWeight: 600, cursor: 'pointer' }}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={loginDemo}
              style={{ flex: 1, padding: '8px', borderRadius: '6px', border: '1px solid #0E9F6E', backgroundColor: '#ECFDF5', color: '#065F46', fontWeight: 600, cursor: 'pointer' }}
            >
              Demo Login
            </button>
          </div>
        </div>
      ) : (
        <>
          <div style={{ fontSize: '13px', color: '#475569', marginBottom: '16px' }}>
            Signed in as <strong>{user?.email}</strong>
          </div>

          {issuedCode && (
            <div style={{ padding: '12px', borderRadius: '6px', backgroundColor: '#ECFDF5', border: '1px solid #A7F3D0', color: '#065F46', marginBottom: '14px', fontSize: '13px' }}>
              Authorization Code generated (no <code>redirect_uri</code> provided):{' '}
              <code style={{ fontWeight: 700, fontSize: '15px' }}>{issuedCode}</code>
            </div>
          )}

          <div style={{ display: 'flex', gap: '10px' }}>
            <button
              type="button"
              onClick={() => void handleAuthorize()}
              style={{ flex: 1, padding: '10px', borderRadius: '6px', border: 'none', backgroundColor: '#0E9F6E', color: '#FFFFFF', fontWeight: 700, cursor: 'pointer' }}
            >
              Authorize Desktop App
            </button>
            <button
              type="button"
              onClick={handleDeny}
              style={{ flex: 1, padding: '10px', borderRadius: '6px', border: '1px solid #CBD5E1', backgroundColor: '#FFFFFF', color: '#334155', fontWeight: 600, cursor: 'pointer' }}
            >
              Deny
            </button>
          </div>
        </>
      )}
    </div>
  );
}