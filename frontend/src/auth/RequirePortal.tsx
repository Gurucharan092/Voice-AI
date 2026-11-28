import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from './AuthContext';
import type { PortalRole } from './AuthContext';

export default function RequirePortal({
  role,
  children,
}: {
  role: PortalRole;
  children: React.ReactNode;
}) {
  const { session, role: assignedRole, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return <div className="min-h-screen grid place-items-center bg-slate-950 text-slate-200">Checking sign-in…</div>;
  }
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (assignedRole !== role) {
    return (
      <Navigate
        to={assignedRole === 'emt' ? '/emt' : assignedRole === 'er' ? '/er' : '/login'}
        replace
      />
    );
  }
  return children;
}
