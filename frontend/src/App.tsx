import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth/AuthContext';
import LoginPage from './auth/LoginPage';
import RequirePortal from './auth/RequirePortal';
import SignUpPage from './auth/SignUpPage';
import EmtPage from './pages/Emt';
import ErPage from './pages/Er';

function PortalRedirect() {
  const { session, role, loading } = useAuth();
  if (loading) return <div className="min-h-screen grid place-items-center bg-slate-950 text-slate-200">Loading…</div>;
  if (!session || !role || role === 'admin') return <Navigate to="/login" replace />;
  return <Navigate to={role === 'emt' ? '/emt' : '/er'} replace />;
}

function AppRoutes() {
  return (
    <>
      <Routes>
        <Route path="/" element={<PortalRedirect />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignUpPage />} />
        <Route path="/emt" element={<RequirePortal role="emt"><EmtPage /></RequirePortal>} />
        <Route path="/er" element={<RequirePortal role="er"><ErPage /></RequirePortal>} />
        <Route path="*" element={<PortalRedirect />} />
      </Routes>
    </>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
