import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

interface ConnectedDevice {
  id: string;
  deviceName: string;
  platform: string;
  lastActive?: string;
  lastSeenAt?: string;
  isCurrent?: boolean;
}

interface UsageSummary {
  tier: 'FREE' | 'STUDENT_PRO' | string;
  tierDisplayName: string;
  periodMonth?: string;
  billingCycleReset: string;
  ttsCharsUsed: number;
  ttsCharsLimit: number;
  ttsCacheHitCharsSaved: number;
  estimatedCostSavedEur: number;
  ocrPagesUsed: number;
  ocrPagesLimit: number;
  simulationEnabled: boolean;
}

function getNextBillingResetDate(): string {
  const now = new Date();
  const nextMonth = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1));
  return nextMonth.toISOString().slice(0, 10);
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
    deviceName: 'Web Browser — Platform PWA Studio',
    platform: 'Web Browser',
    lastActive: 'Current session',
    isCurrent: true,
  },
];

function createMockUsage(): UsageSummary {
  return {
    tier: 'FREE',
    tierDisplayName: 'Free',
    billingCycleReset: getNextBillingResetDate(),
    ttsCharsUsed: 3250,
    ttsCharsLimit: 10000,
    ttsCacheHitCharsSaved: 4800,
    estimatedCostSavedEur: 0.072,
    ocrPagesUsed: 3,
    ocrPagesLimit: 10,
    simulationEnabled: true,
  };
}

export function AccountPage() {
  const { isAuthenticated, user, token, deviceId: currentDeviceId, refreshSession, loginDemo, logout } = useAuth();
  const [devices, setDevices] = useState<ConnectedDevice[]>(MOCK_DEVICES);
  const [usage, setUsage] = useState<UsageSummary>(createMockUsage);
  const [statusMsg, setStatusMsg] = useState<string>('');
  const [errorMsg, setErrorMsg] = useState<string>('');
  const [usingMock, setUsingMock] = useState<boolean>(true);
  const [switchingTier, setSwitchingTier] = useState<boolean>(false);

  useEffect(() => {
    if (!isAuthenticated) return;

    let active = true;
    const loadAccountData = async () => {
      try {
        let activeToken = token;
        let headers: Record<string, string> = activeToken ? { Authorization: `Bearer ${activeToken}` } : {};
        let [devRes, usageRes] = await Promise.all([
          fetch('/api/v1/devices', { headers }),
          fetch('/api/v1/usage/summary', { headers }),
        ]);

        if (active && (devRes.status === 401 || usageRes.status === 401)) {
          const refreshed = await refreshSession();
          if (refreshed) {
            activeToken = refreshed;
            headers = { Authorization: `Bearer ${activeToken}` };
            [devRes, usageRes] = await Promise.all([
              fetch('/api/v1/devices', { headers }),
              fetch('/api/v1/usage/summary', { headers }),
            ]);
          }
        }

        let loadedReal = false;
        if (active && devRes.ok) {
          const devData = (await devRes.json()) as ConnectedDevice[];
          if (Array.isArray(devData)) {
            setDevices(
              devData.map((item) => ({
                ...item,
                isCurrent: item.isCurrent || (Boolean(currentDeviceId) && item.id === currentDeviceId),
              })),
            );
            loadedReal = true;
          }
        }
        if (active && usageRes.ok) {
          const usageData = (await usageRes.json()) as UsageSummary;
          if (typeof usageData?.ttsCharsUsed === 'number') {
            setUsage(usageData);
            loadedReal = true;
          }
        }
        if (active) {
          setUsingMock(!loadedReal);
        }
      } catch {
        if (active) setUsingMock(true);
      }
    };

    void loadAccountData();
    return () => {
      active = false;
    };
  }, [currentDeviceId, isAuthenticated, refreshSession, token]);

  const handleSimulateTier = async (targetTier: 'FREE' | 'STUDENT_PRO') => {
    setStatusMsg('');
    setErrorMsg('');
    setSwitchingTier(true);

    if (usingMock) {
      setUsage((prev) => ({
        ...prev,
        tier: targetTier,
        tierDisplayName: targetTier === 'STUDENT_PRO' ? 'Student Pro' : 'Free',
        ttsCharsLimit: targetTier === 'STUDENT_PRO' ? 300000 : 10000,
        ocrPagesLimit: targetTier === 'STUDENT_PRO' ? 250 : 10,
      }));
      setStatusMsg(
        `Preview switched to ${targetTier === 'STUDENT_PRO' ? 'Student Pro' : 'Free'} tier.`,
      );
      setSwitchingTier(false);
      return;
    }

    try {
      const res = await fetch('/api/v1/subscriptions/simulate-tier', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ tier: targetTier }),
      });
      if (!res.ok) {
        setErrorMsg(`Could not switch tier (HTTP ${res.status}).`);
        return;
      }
      const updated = (await res.json()) as UsageSummary;
      setUsage(updated);
      setStatusMsg(`Account tier switched to ${updated.tierDisplayName}.`);
    } catch {
      setErrorMsg('Network error while switching simulated tier.');
    } finally {
      setSwitchingTier(false);
    }
  };

  const handleRevokeDevice = async (device: ConnectedDevice) => {
    setStatusMsg('');
    setErrorMsg('');

    if (device.isCurrent) {
      logout();
      return;
    }

    try {
      const res = await fetch(`/api/v1/devices/${encodeURIComponent(device.id)}`, {
        method: 'DELETE',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });

      if (!res.ok && !usingMock && res.status !== 404 && res.status < 500) {
        setErrorMsg(`Could not disconnect "${device.deviceName}" (HTTP ${res.status}).`);
        return;
      }
    } catch {
      if (!usingMock) {
        setErrorMsg(`Network error while disconnecting "${device.deviceName}".`);
        return;
      }
    }

    setDevices((prev) => prev.filter((d) => d.id !== device.id));
    setStatusMsg(`Device "${device.deviceName}" disconnected.`);
  };

  if (!isAuthenticated) {
    return (
      <div
        style={{
          maxWidth: '540px',
          margin: '40px auto',
          padding: '24px',
          border: '1px solid #CBD5E1',
          borderRadius: '10px',
          backgroundColor: '#FFFFFF',
          color: '#0F172A',
          textAlign: 'center',
          fontFamily: 'system-ui, sans-serif',
        }}
      >
        <h1 style={{ marginTop: 0, marginBottom: '10px', fontSize: '22px', color: '#0F172A' }}>
          Account, Connected Devices &amp; Quotas
        </h1>
        <p style={{ color: '#475569', fontSize: '14px' }}>
          Sign in to view your connected Desktop/Web devices and monthly Cloud TTS / ML OCR usage
          quotas.
        </p>
        <div
          style={{
            display: 'flex',
            gap: '10px',
            justifyContent: 'center',
            flexWrap: 'wrap',
            marginTop: '18px',
          }}
        >
          <Link
            to="/login"
            style={{
              padding: '10px 16px',
              borderRadius: '6px',
              backgroundColor: '#155EEF',
              color: '#FFFFFF',
              textDecoration: 'none',
              fontWeight: 700,
              fontSize: '14px',
            }}
          >
            Sign In
          </Link>
          <button
            type="button"
            onClick={loginDemo}
            style={{
              padding: '10px 16px',
              borderRadius: '6px',
              border: '1px solid #0E9F6E',
              backgroundColor: '#ECFDF5',
              color: '#065F46',
              fontWeight: 700,
              fontSize: '14px',
              cursor: 'pointer',
            }}
          >
            Enter Demo Mode
          </button>
        </div>
      </div>
    );
  }

  const ttsPercent = Math.min(
    100,
    Math.round((usage.ttsCharsUsed / Math.max(1, usage.ttsCharsLimit)) * 100),
  );
  const ocrPercent = Math.min(
    100,
    Math.round((usage.ocrPagesUsed / Math.max(1, usage.ocrPagesLimit)) * 100),
  );
  const isPro = usage.tier === 'STUDENT_PRO';

  return (
    <div
      style={{
        maxWidth: '900px',
        margin: '0 auto',
        padding: '24px',
        fontFamily: 'system-ui, sans-serif',
        color: '#0F172A',
      }}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '10px',
          marginBottom: '20px',
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: '28px', color: '#0F172A' }}>
            Account, Devices &amp; Monthly Quota
          </h1>
          <p style={{ margin: '4px 0 0 0', color: '#475569', fontSize: '14px' }}>
            Signed in as <strong style={{ color: '#0F172A' }}>{user?.name}</strong> ({user?.email})
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <span
            style={{
              padding: '4px 10px',
              borderRadius: '999px',
              backgroundColor: '#ECFDF5',
              color: '#065F46',
              fontSize: '12px',
              fontWeight: 700,
            }}
          >
            15m JWT + Rotating Refresh
          </span>
          <span
            style={{
              padding: '4px 12px',
              borderRadius: '999px',
              backgroundColor: isPro ? '#EDE9FE' : '#E0F2FE',
              color: isPro ? '#5B21B6' : '#075985',
              fontSize: '12px',
              fontWeight: 700,
            }}
          >
            Plan: {usage.tierDisplayName || usage.tier}
          </span>
          {usingMock && (
            <span
              style={{
                padding: '4px 10px',
                borderRadius: '999px',
                backgroundColor: '#FEF3C7',
                color: '#92400E',
                fontSize: '12px',
                fontWeight: 700,
              }}
            >
              Demonstration Quota &amp; Devices Preview
            </span>
          )}
        </div>
      </div>

      {statusMsg && (
        <div
          role="status"
          style={{
            padding: '10px 14px',
            borderRadius: '6px',
            backgroundColor: '#EFF6FF',
            border: '1px solid #BFDBFE',
            color: '#1E3A8A',
            marginBottom: '16px',
            fontSize: '14px',
          }}
        >
          {statusMsg}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          style={{
            padding: '10px 14px',
            borderRadius: '6px',
            backgroundColor: '#FEF2F2',
            border: '1px solid #FECACA',
            color: '#991B1B',
            marginBottom: '16px',
            fontSize: '14px',
          }}
        >
          {errorMsg}
        </div>
      )}

      {/* Monthly Cloud TTS & ML OCR Quotas */}
      <section
        style={{
          padding: '20px',
          borderRadius: '10px',
          border: '1px solid #CBD5E1',
          backgroundColor: '#FFFFFF',
          color: '#0F172A',
          marginBottom: '24px',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '8px',
            marginBottom: '16px',
          }}
        >
          <h2 style={{ margin: 0, fontSize: '18px', color: '#0F172A' }}>
            Monthly Cloud TTS &amp; ML OCR Quotas
          </h2>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '12px', color: '#475569' }}>
              Resets on {usage.billingCycleReset}
            </span>
            {usage.simulationEnabled && (
              <button
                type="button"
                disabled={switchingTier}
                onClick={() => void handleSimulateTier(isPro ? 'FREE' : 'STUDENT_PRO')}
                style={{
                  padding: '6px 12px',
                  borderRadius: '6px',
                  border: '1px solid #7E22CE',
                  backgroundColor: isPro ? '#FFFFFF' : '#F3E8FF',
                  color: '#5B21B6',
                  fontSize: '12px',
                  fontWeight: 700,
                  cursor: switchingTier ? 'wait' : 'pointer',
                }}
              >
                {switchingTier
                  ? 'Switching...'
                  : isPro
                    ? 'Simulate Free Tier (10k chars / 10 pages)'
                    : 'Simulate Student Pro (300k chars / 250 pages)'}
              </button>
            )}
          </div>
        </div>

        {/* Cloud TTS Bar */}
        <div style={{ marginBottom: '18px' }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '6px',
              fontSize: '14px',
              marginBottom: '6px',
              color: '#0F172A',
            }}
          >
            <strong>Cloud Neural TTS Synthesis</strong>
            <span style={{ color: '#334155' }}>
              {usage.ttsCharsUsed.toLocaleString()} / {usage.ttsCharsLimit.toLocaleString()}{' '}
              characters ({ttsPercent}%)
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="Cloud Neural TTS monthly usage"
            aria-valuenow={ttsPercent}
            aria-valuemin={0}
            aria-valuemax={100}
            style={{
              width: '100%',
              height: '12px',
              backgroundColor: '#E2E8F0',
              borderRadius: '999px',
              overflow: 'hidden',
            }}
          >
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
        <div style={{ marginBottom: '18px' }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '6px',
              fontSize: '14px',
              marginBottom: '6px',
              color: '#0F172A',
            }}
          >
            <strong>ML Handwriting &amp; Document OCR</strong>
            <span style={{ color: '#334155' }}>
              {usage.ocrPagesUsed} / {usage.ocrPagesLimit} pages ({ocrPercent}%)
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="ML Handwriting and Document OCR monthly usage"
            aria-valuenow={ocrPercent}
            aria-valuemin={0}
            aria-valuemax={100}
            style={{
              width: '100%',
              height: '12px',
              backgroundColor: '#E2E8F0',
              borderRadius: '999px',
              overflow: 'hidden',
            }}
          >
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

        {/* Cache Hit Savings Card */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '12px',
            padding: '12px 14px',
            borderRadius: '8px',
            backgroundColor: '#ECFDF5',
            border: '1px solid #A7F3D0',
            color: '#065F46',
            fontSize: '13px',
          }}
        >
          <div>
            <strong>SHA-256 TTS Cache Savings:</strong>{' '}
            {usage.ttsCacheHitCharsSaved.toLocaleString()} characters served free from cache this
            month (not deducted from your quota).
          </div>
          <div style={{ fontWeight: 700 }}>
            Est. Cloud Cost Saved: €{usage.estimatedCostSavedEur.toFixed(4)}
          </div>
        </div>
      </section>

      {/* Connected Devices */}
      <section
        style={{
          padding: '20px',
          borderRadius: '10px',
          border: '1px solid #CBD5E1',
          backgroundColor: '#FFFFFF',
          color: '#0F172A',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '8px',
            marginBottom: '14px',
          }}
        >
          <h2 style={{ margin: 0, fontSize: '18px', color: '#0F172A' }}>
            Connected Devices ({devices.length})
          </h2>
          <Link
            to="/oauth/consent?client_id=dyslexia-reader-desktop-cpp"
            style={{ fontSize: '13px', color: '#155EEF', fontWeight: 600 }}
          >
            Test Desktop PKCE Consent →
          </Link>
        </div>

        {devices.length === 0 ? (
          <p style={{ color: '#475569', fontSize: '14px' }}>No connected devices found.</p>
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
                      <span
                        style={{
                          marginLeft: '6px',
                          fontSize: '11px',
                          padding: '2px 6px',
                          borderRadius: '4px',
                          backgroundColor: '#DBEAFE',
                          color: '#1E3A8A',
                        }}
                      >
                        This browser
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: '12px', color: '#475569', marginTop: '2px' }}>
                    {device.platform} • {device.lastActive ?? device.lastSeenAt ?? 'Connected'}
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => void handleRevokeDevice(device)}
                  style={{
                    padding: '6px 12px',
                    borderRadius: '6px',
                    border: device.isCurrent ? '1px solid #CBD5E1' : '1px solid #FCA5A5',
                    backgroundColor: device.isCurrent ? '#FFFFFF' : '#FEF2F2',
                    color: device.isCurrent ? '#334155' : '#991B1B',
                    fontSize: '13px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {device.isCurrent ? 'Sign Out' : 'Disconnect'}
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
