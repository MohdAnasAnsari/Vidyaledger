import { useTranslation } from 'react-i18next';
import { Navigate, Outlet, useLocation } from 'react-router';
import { useAuth } from '../features/auth/useAuth';
import { ServerStatus } from '../features/health/ServerStatus';
import type { Role } from '../features/auth/types';
import { NotFoundPage } from './NotFoundPage';

/** Start-up screen while the session is restored; shows the wake-up countdown if needed. */
export function Splash() {
  const { t } = useTranslation();
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-6 px-6 text-center">
      <img src="/logo.svg" alt="" width={64} height={64} className="h-16 w-16 rounded-2xl" />
      <p className="text-xl font-bold">{t('app.name')}</p>
      <div className="w-full max-w-sm text-left">
        <ServerStatus />
      </div>
    </div>
  );
}

/** Signed-in only. Sends users who must change their PIN/password to that screen first. */
export function RequireAuth() {
  const { status, me, studentId } = useAuth();
  const location = useLocation();

  if (status === 'loading' || status === 'waking') return <Splash />;
  if (status === 'anonymous' || !me) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  if (me.must_change_secret && location.pathname !== '/change-secret') {
    return <Navigate to="/change-secret" replace />;
  }
  // Sibling logins choose a child first (brief §7).
  if (
    me.role === 'STUDENT' &&
    !me.must_change_secret &&
    me.students.length > 1 &&
    !studentId &&
    location.pathname !== '/select-student'
  ) {
    return <Navigate to="/select-student" replace />;
  }
  return <Outlet />;
}

export function RequireRole({ roles }: { roles: Role[] }) {
  const { me } = useAuth();
  if (!me || !roles.includes(me.role)) return <NotFoundPage />;
  return <Outlet />;
}

/** Login screen is for signed-out users only. */
export function RedirectIfAuthenticated() {
  const { status, me } = useAuth();
  if (status === 'loading') return <Splash />;
  if ((status === 'authenticated' || status === 'offline') && me) {
    return <Navigate to={me.must_change_secret ? '/change-secret' : '/'} replace />;
  }
  return <Outlet />;
}
