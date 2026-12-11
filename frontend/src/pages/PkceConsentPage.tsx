import { useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

function parseAllowedDesktopRedirectUri(raw: string): URL | null {
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol === 'dyslexiareader:') {
      return parsed;
    }
    if (
      parsed.protocol === 'http:' &&
      (parsed.hostname === '127.0.0.1' ||
        parsed.hostname === 'localhost' ||
        parsed.hostname === '[::1]')
    ) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}

function generateSecureDemoCode(): string {
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('').toUpperCase();
  return `pkce_${hex.slice(0, 16)}`;
}

export function PkceConsentPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { isAuthenticated, user, token, loginDemo } = useAuth();
  const [issuedCode, setIssuedCode] = useState<string>('');
  const [copied, setCopied] = useState<boolean>(false);
  const [authorizing, setAuthorizing] = useState<boolean>(false);

  const clientId = searchParams.get('client_id') || 'dyslexia-reader-desktop-cpp';
  const rawRedirectUri = searchParams.get('redirect_uri') || '';
  const state = searchParams.get('state') || '';
  const codeChallenge = searchParams.get('code_challenge') || 'demo-pkce-challenge';

  const validatedRedirect = useMemo(
    () => parseAllowedDesktopRedirectUri(rawRedirectUri),
    [rawRedirectUri],
  );
  const hasInvalidRedirect = rawRedirectUri.length > 0 && validatedRedirect === null;

  const handleAuthorize = async () => {
    if (hasInvalidRedirect) return;
    setAuthorizing(true);
    setCopied(false);

    let authCode = generateSecureDemoCode();

    try {
      const res = await fetch('/api/v1/oauth/authorize', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          clientId,
          redirectUri: validatedRedirect ? validatedRedirect.toString() : '',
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
      // Fall back to demonstration PKCE code when OAuth backend is offline
    } finally {
      setAuthorizing(false);
    }

    if (validatedRedirect) {
      const target = new URL(validatedRedirect.toString());
      target.searchParams.set('code', authCode);
      if (state) target.searchParams.set('state', state);
      window.location.href = target.toString();
      return;
    }

    setIssuedCode(authCode);
  };

  const handleDeny = () => {
    if (validatedRedirect) {
      const target = new URL(validatedRedirect.toString());
      target.searchParams.set('error', 'access_denied');
      if (state) target.searchParams.set('state', state);
      window.location.href = target.toString();
      return;
    }
    navigate('/playground');
  };

  const handleCopyCode = () => {
    if (!issuedCode || !navigator.clipboard?.writeText) return;
    void navigator.clipboard
      .writeText(issuedCode)
      .then(() => setCopied(true))
      .catch(() => {});
  };

  return (
    <div
      style={{
        maxWidth: '500px',
        margin: '40px auto',
        padding: '24px',
        border: '1px solid #CBD5E1',
        borderRadius: '10px',
        fontFamily: 'system-ui, sans-serif',
        backgroundColor: '#FFFFFF',
        color: '#0F172A',
      }}
    >
      <span
        style={{
          fontSize: '12px',
          fontWeight: 700,
          padding: '3px 8px',
          borderRadius: '999px',
          backgroundColor: '#E0E7FF',
          color: '#1E3A8A',
        }}
      >
        OAuth 2.0 + PKCE Authorization
      </span>
      <h1 style={{ marginTop: '12px', marginBottom: '6px', fontSize: '22px', color: '#0F172A' }}>
        Authorize Desktop Application
      </h1>
      <p style={{ color: '#475569', fontSize: '14px', marginTop: 0, marginBottom: '16px' }}>
        <strong>{clientId}</strong> is requesting permission to connect to your DyslexiaReader
        account.
      </p>

      {hasInvalidRedirect && (
        <div
          role="alert"
          style={{
            padding: '12px',
            marginBottom: '16px',
            borderRadius: '8px',
            backgroundColor: '#FEF2F2',
            border: '1px solid #FECACA',
            color: '#991B1B',
            fontSize: '13px',
          }}
        >
          <strong>Invalid redirect URI blocked:</strong> Desktop PKCE callbacks must target
          loopback (<code>http://127.0.0.1</code> / <code>http://localhost</code>) or the{' '}
          <code>dyslexiareader://</code> scheme.
        </div>
      )}

      <div
        style={{
          padding: '12px 14px',
          borderRadius: '8px',
          backgroundColor: '#F8FAFC',
          border: '1px solid #E2E8F0',
          fontSize: '13px',
          marginBottom: '16px',
          color: '#0F172A',
        }}
      >
        <div style={{ fontWeight: 700, marginBottom: '6px' }}>Requested Permissions:</div>
        <ul style={{ margin: 0, paddingLeft: '18px', color: '#334155', lineHeight: 1.6 }}>
          <li>Sync reading profile settings (font, spacing, colors, aids)</li>
          <li>Use monthly Cloud TTS &amp; OCR quota from your account</li>
          <li>Register this computer in Connected Devices</li>
        </ul>
      </div>

      {!isAuthenticated ? (
        <div
          style={{
            padding: '14px',
            borderRadius: '8px',
            backgroundColor: '#FFFBEB',
            border: '1px solid #FDE68A',
            marginBottom: '14px',
          }}
        >
          <p style={{ margin: '0 0 10px 0', fontSize: '13px', color: '#92400E' }}>
            You need to be signed in before authorizing the Desktop app.
          </p>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              onClick={() =>
                navigate('/login', { state: { from: `/oauth/consent?${searchParams.toString()}` } })
              }
              style={{
                flex: 1,
                padding: '8px',
                borderRadius: '6px',
                border: 'none',
                backgroundColor: '#155EEF',
                color: '#FFFFFF',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={loginDemo}
              style={{
                flex: 1,
                padding: '8px',
                borderRadius: '6px',
                border: '1px solid #0E9F6E',
                backgroundColor: '#ECFDF5',
                color: '#065F46',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Demo Login
            </button>
          </div>
        </div>
      ) : (
        <>
          <div style={{ fontSize: '13px', color: '#475569', marginBottom: '16px' }}>
            Signed in as <strong style={{ color: '#0F172A' }}>{user?.email}</strong>
          </div>

          {issuedCode && (
            <div
              role="status"
              style={{
                padding: '12px',
                borderRadius: '6px',
                backgroundColor: '#ECFDF5',
                border: '1px solid #A7F3D0',
                color: '#065F46',
                marginBottom: '14px',
                fontSize: '13px',
                display: 'flex',
                flexDirection: 'column',
                gap: '8px',
              }}
            >
              <div>
                Authorization Code generated (no <code>redirect_uri</code> provided):
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <code
                  style={{
                    fontWeight: 700,
                    fontSize: '15px',
                    backgroundColor: '#D1FAE5',
                    color: '#064E3B',
                  }}
                >
                  {issuedCode}
                </code>
                <button
                  type="button"
                  onClick={handleCopyCode}
                  style={{
                    padding: '4px 10px',
                    borderRadius: '6px',
                    border: '1px solid #0E9F6E',
                    backgroundColor: '#FFFFFF',
                    color: '#065F46',
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {copied ? 'Copied!' : 'Copy Code'}
                </button>
              </div>
            </div>
          )}

          <div style={{ display: 'flex', gap: '10px' }}>
            <button
              type="button"
              disabled={authorizing || hasInvalidRedirect}
              onClick={() => void handleAuthorize()}
              style={{
                flex: 1,
                padding: '10px',
                borderRadius: '6px',
                border: 'none',
                backgroundColor: authorizing || hasInvalidRedirect ? '#94A3B8' : '#0E9F6E',
                color: '#FFFFFF',
                fontWeight: 700,
                cursor: authorizing || hasInvalidRedirect ? 'not-allowed' : 'pointer',
              }}
            >
              {authorizing ? 'Authorizing...' : 'Authorize Desktop App'}
            </button>
            <button
              type="button"
              onClick={handleDeny}
              style={{
                flex: 1,
                padding: '10px',
                borderRadius: '6px',
                border: '1px solid #CBD5E1',
                backgroundColor: '#FFFFFF',
                color: '#334155',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Deny
            </button>
          </div>
        </>
      )}
    </div>
  );
}
