import { BrowserRouter, Routes, Route, Navigate, NavLink } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { PlaygroundPage } from './pages/PlaygroundPage';
import { StudioPage } from './pages/StudioPage';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { PkceConsentPage } from './pages/PkceConsentPage';
import { AccountPage } from './pages/AccountPage';

function Navbar() {
  const { isAuthenticated, user, logout } = useAuth();

  const linkStyle = ({ isActive }: { isActive: boolean }) => ({
    padding: '8px 14px',
    borderRadius: '6px',
    textDecoration: 'none',
    fontWeight: isActive ? 700 : 500,
    backgroundColor: isActive ? '#DBEAFE' : 'transparent',
    color: isActive ? '#1E3A8A' : '#1F2937',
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
        borderBottom: '1px solid #E2E8F0',
        backgroundColor: '#FFFFFF',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
        <strong style={{ marginRight: '12px', fontSize: '18px', color: '#0F172A' }}>
          DyslexiaReader
        </strong>
        <NavLink to="/playground" style={linkStyle}>
          Reader Playground
        </NavLink>
        <NavLink to="/studio" style={linkStyle}>
          Upload Studio
        </NavLink>
        <NavLink to="/account" style={linkStyle}>
          Devices &amp; Quota
        </NavLink>
      </div>

      <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
        {isAuthenticated ? (
          <>
            <span style={{ fontSize: '14px', color: '#334155', fontWeight: 500 }}>
              {user?.email}
            </span>
            <button
              type="button"
              onClick={logout}
              style={{
                padding: '6px 12px',
                borderRadius: '6px',
                border: '1px solid #CBD5E1',
                backgroundColor: '#F8FAFC',
                color: '#0F172A',
                fontWeight: 600,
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

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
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
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
