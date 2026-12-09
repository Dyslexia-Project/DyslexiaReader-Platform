import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

interface ConnectedDevice {
  id: string;
  deviceName: string;
  platform: string;
  lastActive: string;
  isCurrent?: boolean;
}

interface MonthlyQuota {
  ttsCharsUsed: number;
  ttsCharsLimit: number;
  ocrPagesUsed: number;
  ocrPagesLimit: number;
  billingCycleReset: string;
}

const MOCK_DEVICES: ConnectedDevice[] = [
  {
    id: 'dev-win-cpp-01',
    deviceName: 'Windows 11 — DyslexiaReader Desktop (C++)',
    platform: 'Desktop PKCE',
    lastActive: 'Active 12 mins ago',
  },
  {
    id: 'dev-web-pwa-02',
    deviceName: 'Chrome Browser — Web PWA Studio',
    platform: 'Web Browser',
    lastActive: 'Current session',
    isCurrent: true,
  },
];

const MOCK_QUOTA: MonthlyQuota = {
  ttsCharsUsed: 14250,
  ttsCharsLimit: 50000,
  ocrPagesUsed: 23,
  ocrPagesLimit: 100,
  billingCycleReset: '2027-01-01',
};

export function AccountPage() {
  const { isAuthenticated, user, token, loginDemo } = useAuth();
  const [devices, setDevices] = useState<ConnectedDevice[]>(MOCK_DEVICES);
  const [quota, setQuota] = useState<MonthlyQuota>(MOCK_QUOTA);
  const [statusMsg, setStatusMsg] = useState<string>('');
  const [usingMock, setUsingMock] = useState<boolean>(true);

  useEffect(() => {
    if (!isAuthenticated) return;

    const loadAccountData = async () => {
      try {
        const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
        const [devRes, quotaRes] = await Promise.all([
          fetch('/api/v1/devices', { headers }),
          fetch('/api/v1/quotas/me', { headers }),
        ]);

        if (devRes.ok) {
          const devData = (await devRes.json()) as ConnectedDevice[];
          if (Array.isArray(devData)) {
            setDevices(devData);
            setUsingMock(false);
          }
        }
        if (quotaRes.ok) {
          const quotaData = (await quotaRes.json()) as MonthlyQuota;
          if (typeof quotaData?.ttsCharsUsed === 'number') {
            setQuota(quotaData);
            setUsingMock(false);
          }
        }
      } catch {
        setUsingMock(true);
      }
    };

    void loadAccountData();
  }, [isAuthenticated, token]);

  const handleRevokeDevice = async (deviceId: string) => {
    setStatusMsg('');
    try {
      await fetch(`/api/v1/devices/${encodeURIComponent(deviceId)}`, {
        method: 'DELETE',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
    } catch {
      // Actualiza estado local incluso si el endpoint está en modo mock
    }
    setDevices((prev) => prev.filter((d) => d.id !== deviceId));
    setStatusMsg(`Device "${deviceId}" disconnected.`);
  };

  if (!isAuthenticated) {
    return (
      <div style={{ maxWidth: '540px', margin: '40px auto', padding: '24px', border: '1px solid #E2E8F0', borderRadius: '10px', textAlign: 'center', fontFamily: 'system-ui, sans-serif' }}>
        <h2 style={{ marginTop: 0 }}>Account, Connected Devices &amp; Quotas</h2>
        <p style={{ color: '#475569' }}>
          Sign in to view your connected Desktop/Web devices and monthly Cloud TTS / ML OCR usage quotas.
        </p>
        <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', marginTop: '16px' }}>
          <Link
            to="/login"
            style={{ padding: '10px 16px', borderRadius: '6px', backgroundColor: '#155EEF', color: '#FFFFFF', textDecoration: 'none', fontWeight: 700 }}
          >
            Sign In
          </Link>
          <button
            type="button"
            onClick={loginDemo}
            style={{ padding: '10px 16px', borderRadius: '6px', border: '1px solid #0E9F6E', backgroundColor: '#ECFDF5', color: '#065F46', fontWeight: 700, cursor: 'pointer' }}
          >
            Enter Demo Mode
          </button>
        </div>
      </div>
    );
  }

  const ttsPercent = Math.min(100, Math.round((quota.ttsCharsUsed / Math.max(1, quota.ttsCharsLimit)) * 100));
  const ocrPercent = Math.min(100, Math.round((quota.ocrPagesUsed / Math.max(1, quota.ocrPagesLimit)) * 100));

  return (
    <div style={{ maxWidth: '900px', margin: '0 auto', padding: '24px', fontFamily: 'system-ui, sans-serif' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '20px' }}>
        <div>
          <h1 style={{ margin: 0 }}>Account, Devices &amp; Monthly Quota</h1>
          <p style={{ margin: '4px 0 0 0', color: '#475569', fontSize: '14px' }}>
            Signed in as <strong>{user?.name}</strong> ({user?.email})
          </p>
        </div>
        {usingMock && (
          <span style={{ padding: '4px 10px', borderRadius: '999px', backgroundColor: '#FEF3C7', color: '#92400E', fontSize: '12px', fontWeight: 700 }}>
            Mock Quota &amp; Devices Preview
          </span>
        )}
      </div>

      {statusMsg && (
        <div style={{ padding: '10px 14px', borderRadius: '6px', backgroundColor: '#EFF6FF', color: '#1E3A8A', marginBottom: '16px', fontSize: '14px' }}>
          {statusMsg}
        </div>
      )}

      {/* Barras de Cuota Mensual (Cloud TTS & ML OCR) */}
      <section style={{ padding: '20px', borderRadius: '10px', border: '1px solid #E2E8F0', backgroundColor: '#FFFFFF', marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <h2 style={{ margin: 0, fontSize: '18px' }}>Monthly Cloud TTS &amp; ML OCR Quotas</h2>
          <span style={{ fontSize: '12px', color: '#64748B' }}>Resets on {quota.billingCycleReset}</span>
        </div>

        {/* Cloud TTS Bar */}
        <div style={{ marginBottom: '18px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '14px', marginBottom: '6px' }}>
            <strong>Cloud Neural TTS Synthesis</strong>
            <span>
              {quota.ttsCharsUsed.toLocaleString()} / {quota.ttsCharsLimit.toLocaleString()} characters ({ttsPercent}%)
            </span>
          </div>
          <div style={{ width: '100%', height: '12px', backgroundColor: '#E2E8F0', borderRadius: '999px', overflow: 'hidden' }}>
            <div
              style={{
                width: `${ttsPercent}%`,
                height: '100%',
                backgroundColor: ttsPercent > 85 ? '#DC2626' : '#7E22CE',
                transition: 'width 0.25s ease',
              }}
            />
          </div>
        </div>

        {/* ML OCR Bar */}
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '14px', marginBottom: '6px' }}>
            <strong>ML Handwriting &amp; Document OCR</strong>
            <span>
              {quota.ocrPagesUsed} / {quota.ocrPagesLimit} pages ({ocrPercent}%)
            </span>
          </div>
          <div style={{ width: '100%', height: '12px', backgroundColor: '#E2E8F0', borderRadius: '999px', overflow: 'hidden' }}>
            <div
              style={{
                width: `${ocrPercent}%`,
                height: '100%',
                backgroundColor: ocrPercent > 85 ? '#DC2626' : '#155EEF',
                transition: 'width 0.25s ease',
              }}
            />
          </div>
        </div>
      </section>

      {/* Dispositivos Conectados */}
      <section style={{ padding: '20px', borderRadius: '10px', border: '1px solid #E2E8F0', backgroundColor: '#FFFFFF' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <h2 style={{ margin: 0, fontSize: '18px' }}>Connected Devices ({devices.length})</h2>
          <Link to="/oauth/consent?client_id=dyslexia-reader-desktop-cpp" style={{ fontSize: '13px', color: '#155EEF' }}>
            Test Desktop PKCE Consent →
          </Link>
        </div>

        {devices.length === 0 ? (
          <p style={{ color: '#64748B', fontSize: '14px' }}>No connected devices found.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {devices.map((device) => (
              <div
                key={device.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '10px',
                  padding: '12px 14px',
                  borderRadius: '8px',
                  border: '1px solid #E2E8F0',
                  backgroundColor: '#F8FAFC',
                }}
              >
                <div>
                  <div style={{ fontWeight: 700, fontSize: '14px', color: '#0F172A' }}>
                    {device.deviceName}{' '}
                    {device.isCurrent && (
                      <span style={{ marginLeft: '6px', fontSize: '11px', padding: '2px 6px', borderRadius: '4px', backgroundColor: '#DBEAFE', color: '#1E3A8A' }}>
                        This browser
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: '12px', color: '#64748B', marginTop: '2px' }}>
                    {device.platform} • {device.lastActive}
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => void handleRevokeDevice(device.id)}
                  style={{
                    padding: '6px 12px',
                    borderRadius: '6px',
                    border: '1px solid #FCA5A5',
                    backgroundColor: '#FEF2F2',
                    color: '#991B1B',
                    fontSize: '13px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Disconnect
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}