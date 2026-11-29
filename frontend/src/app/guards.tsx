import { useTranslation } from 'react-i18next';
import { Navigate, Outlet, useLocation } from 'react-router';
import { Button, Spinner } from '../components/ui';
import { useAuth } from '../features/auth/useAuth';
import type { Role } from '../features/auth/types';
import { NotFoundPage } from './NotFoundPage';

export function Splash({ waking, onRetry }: { waking?: boolean; onRetry?: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 px-6 text-center">
      <img src="/logo.svg" alt="" width={64} height={64} className="h-16 w-16 rounded-2xl" />
      <Spinner />
      <p role="status" className="max-w-xs text-slate-700">
        {waking ? t('server.waking') : t('server.connecting')}
      </p>
      {waking && onRetry ? (
        <Button variant="secondary" onClick={onRetry}>
          {t('server.retry')}
        </Button>
      ) : null}
    </div>
  );
}

/** Signed-in only. Sends users who must change their PIN/password to that screen first. */
export function RequireAuth() {
  const { status, me, retryBoot, studentId } = useAuth();
  const location = useLocation();

  if (status === 'loading') return <Splash />;
  if (status === 'waking') return <Splash waking onRetry={retryBoot} />;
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
