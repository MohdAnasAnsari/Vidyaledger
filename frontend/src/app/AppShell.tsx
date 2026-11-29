import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { NavLink, Outlet } from 'react-router';
import { Icon } from '../components/icons';
import { useMe } from '../features/auth/useAuth';
import { useUnreadCount } from '../features/notifications/api';
import { navFor } from './nav';

function useOnline(): boolean {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => {
      window.removeEventListener('online', up);
      window.removeEventListener('offline', down);
    };
  }, []);
  return online;
}

export function AppShell() {
  const { t } = useTranslation();
  const me = useMe();
  const online = useOnline();
  const tabs = navFor(me);
  const unread = useUnreadCount();

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-20 bg-indigo-700 pt-[env(safe-area-inset-top)] text-white">
        <div className="mx-auto flex max-w-3xl items-center gap-3 px-4 py-2">
          <img src="/logo.svg" alt="" width={32} height={32} className="h-8 w-8 rounded-lg" />
          <div className="min-w-0 flex-1">
            <p className="truncate font-semibold leading-tight">{me.school.name}</p>
            <p className="truncate text-xs text-indigo-100">{me.full_name}</p>
          </div>
          <NavLink
            to="/notifications"
            aria-label={t('notifications.bell', { count: unread.data ?? 0 })}
            className="relative inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg hover:bg-white/10"
          >
            <Icon name="bell" />
            {(unread.data ?? 0) > 0 && (
              <span className="absolute top-1 right-1 min-w-5 rounded-full bg-red-600 px-1 text-center text-xs font-bold text-white">
                {(unread.data ?? 0) > 9 ? '9+' : unread.data}
              </span>
            )}
          </NavLink>
        </div>
        {!online && (
          <p
            role="status"
            className="bg-amber-400 px-4 py-1 text-center text-sm font-medium text-amber-950"
          >
            {t('common.offline')}
          </p>
        )}
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pt-4 pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
        <Outlet />
      </main>

      <nav
        aria-label={t('nav.label')}
        className="fixed inset-x-0 bottom-0 z-20 border-t border-slate-200 bg-white pb-[env(safe-area-inset-bottom)]"
      >
        <ul className="mx-auto flex max-w-3xl">
          {tabs.map((tab) => (
            <li key={tab.to} className="flex-1">
              <NavLink
                to={tab.to}
                end={tab.to === '/'}
                className={({ isActive }) =>
                  `flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs font-medium ${
                    isActive ? 'text-indigo-700' : 'text-slate-600 hover:text-slate-900'
                  }`
                }
              >
                <Icon name={tab.icon} />
                <span>{t(tab.labelKey)}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
