import { BrowserRouter, Routes, Route, Navigate, NavLink } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ProfileProvider, useProfile } from './context/ProfileContext';
import { Icon } from './components/Icon';
import { PlaygroundPage } from './pages/PlaygroundPage';
import { StudioPage } from './pages/StudioPage';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { PkceConsentPage } from './pages/PkceConsentPage';
import { AccountPage } from './pages/AccountPage';

function Navbar() {
  const { isAuthenticated, user, logout } = useAuth();
  const { theme, fontFamilyCSS } = useProfile();

  const linkStyle = ({ isActive }: { isActive: boolean }) => ({
    display: 'inline-flex',
    alignItems: 'center',
    gap: '6px',
    padding: '8px 14px',
    borderRadius: '10px',
    textDecoration: 'none',
    fontSize: '15px',
    fontWeight: isActive ? 700 : 500,
    backgroundColor: isActive ? theme.focus : 'transparent',
    color: isActive ? theme.onFocus : theme.text,
  });

  return (
    <nav
      aria-label="Primary navigation"
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: '12px',
        padding: '12px 24px',
        borderBottom: `1px solid ${theme.border}`,
        backgroundColor: theme.surface,
        color: theme.text,
        fontFamily: fontFamilyCSS,
      }}
    >
      <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
        <strong style={{ marginRight: '12px', fontSize: '18px', color: theme.text }}>
          DyslexiaReader
        </strong>
        <NavLink to="/playground" style={linkStyle}>
          <Icon name="read" size={18} />
          Reader
        </NavLink>
        <NavLink to="/studio" style={linkStyle}>
          <Icon name="upload" size={18} />
          Upload Studio
        </NavLink>
        <NavLink to="/account" style={linkStyle}>
          <Icon name="settings" size={18} />
          Devices &amp; Quota
        </NavLink>
      </div>

      <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
        {isAuthenticated ? (
          <>
            <span style={{ fontSize: '15px', color: theme.mutedText, fontWeight: 500 }}>
              {user?.email}
            </span>
            <button
              type="button"
              onClick={logout}
              style={{
                padding: '8px 14px',
                borderRadius: '10px',
                border: `1px solid ${theme.border}`,
                backgroundColor: theme.surfaceElevated,
                color: theme.text,
                fontWeight: 600,
                fontSize: '15px',
                cursor: 'pointer',
              }}
            >
              Logout
            </button>
          </>
        ) : (
          <>
            <NavLink to="/login" style={linkStyle}>
              Login
            </NavLink>
            <NavLink to="/register" style={linkStyle}>
              Register
            </NavLink>
          </>
        )}
      </div>
    </nav>
  );
}

function AppShell() {
  const { theme, fontFamilyCSS } = useProfile();
  return (
    <div style={{ backgroundColor: theme.background, color: theme.text, fontFamily: fontFamilyCSS, flex: 1 }}>
      <Navbar />
      <main>
        <Routes>
          <Route path="/" element={<Navigate to="/playground" replace />} />
          <Route path="/playground" element={<PlaygroundPage />} />
          <Route path="/studio" element={<StudioPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/oauth/consent" element={<PkceConsentPage />} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="*" element={<Navigate to="/playground" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <ProfileProvider>
        <BrowserRouter>
          <AppShell />
        </BrowserRouter>
      </ProfileProvider>
    </AuthProvider>
  );
}

export default App;
