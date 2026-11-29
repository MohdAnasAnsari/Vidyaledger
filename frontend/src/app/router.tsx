import { createBrowserRouter } from 'react-router';
import { AuditLogPage } from '../features/audit/AuditLogPage';
import { ChangeSecretPage } from '../features/auth/ChangeSecretPage';
import { LoginPage } from '../features/auth/LoginPage';
import { SettingsPage } from '../features/settings/SettingsPage';
import { TeachersPage } from '../features/teachers/TeachersPage';
import { AppShell } from './AppShell';
import { RedirectIfAuthenticated, RequireAuth, RequireRole } from './guards';
import { HomePage } from './HomePage';
import { MorePage } from './MorePage';
import { NotFoundPage } from './NotFoundPage';

export const router = createBrowserRouter([
  {
    element: <RedirectIfAuthenticated />,
    children: [{ path: '/login', element: <LoginPage /> }],
  },
  {
    element: <RequireAuth />,
    children: [
      { path: '/change-secret', element: <ChangeSecretPage /> },
      {
        element: <AppShell />,
        children: [
          { index: true, path: '/', element: <HomePage /> },
          { path: '/more', element: <MorePage /> },
          {
            element: <RequireRole roles={['HEADMASTER']} />,
            children: [
              { path: '/teachers', element: <TeachersPage /> },
              { path: '/settings', element: <SettingsPage /> },
              { path: '/audit-log', element: <AuditLogPage /> },
            ],
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
]);
