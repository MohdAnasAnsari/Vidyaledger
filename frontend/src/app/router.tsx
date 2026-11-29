import { createBrowserRouter } from 'react-router';
import { AcademicsPage } from '../features/academics/AcademicsPage';
import { AttendancePage } from '../features/attendance/AttendancePage';
import { HolidaysPage } from '../features/attendance/HolidaysPage';
import { MyAttendancePage, TeacherAttendancePage } from '../features/attendance/TeacherAttendance';
import { AuditLogPage } from '../features/audit/AuditLogPage';
import { NewNoticePage } from '../features/notices/NewNoticePage';
import { NoticeDetailPage } from '../features/notices/NoticeDetailPage';
import { NoticesPage } from '../features/notices/NoticesPage';
import { NotificationsPage } from '../features/notifications/NotificationsPage';
import { FeeSetupPage } from '../features/fees/FeeSetupPage';
import { FeesHomePage } from '../features/fees/FeesHomePage';
import { StudentFeesPage } from '../features/fees/StudentFeesPage';
import { SelectStudentPage } from '../features/auth/SelectStudentPage';
import { IntakeQueuePage } from '../features/intake/IntakeQueuePage';
import { IntakeReviewPage } from '../features/intake/IntakeReviewPage';
import { AddStudentPage } from '../features/students/AddStudentPage';
import { StudentDetailPage } from '../features/students/StudentDetailPage';
import { StudentsPage } from '../features/students/StudentsPage';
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
      { path: '/select-student', element: <SelectStudentPage /> },
      {
        element: <AppShell />,
        children: [
          { index: true, path: '/', element: <HomePage /> },
          { path: '/more', element: <MorePage /> },
          { path: '/notifications', element: <NotificationsPage /> },
          { path: '/notices', element: <NoticesPage /> },
          { path: '/notices/:id', element: <NoticeDetailPage /> },
          { path: '/attendance', element: <AttendancePage /> },
          {
            element: <RequireRole roles={['TEACHER', 'HEADMASTER']} />,
            children: [
              { path: '/students', element: <StudentsPage /> },
              { path: '/students/new', element: <AddStudentPage /> },
              { path: '/students/:id', element: <StudentDetailPage /> },
              { path: '/students/:id/fees', element: <StudentFeesPage /> },
              { path: '/intake', element: <IntakeQueuePage /> },
              { path: '/notices/new', element: <NewNoticePage /> },
              { path: '/intake/:id', element: <IntakeReviewPage /> },
            ],
          },
          {
            element: <RequireRole roles={['TEACHER']} />,
            children: [{ path: '/attendance/mine', element: <MyAttendancePage /> }],
          },
          {
            element: <RequireRole roles={['STUDENT', 'HEADMASTER']} />,
            children: [{ path: '/fees', element: <FeesHomePage /> }],
          },
          {
            element: <RequireRole roles={['HEADMASTER']} />,
            children: [
              { path: '/fees/setup', element: <FeeSetupPage /> },
              { path: '/academics', element: <AcademicsPage /> },
              { path: '/teachers', element: <TeachersPage /> },
              { path: '/attendance/teachers', element: <TeacherAttendancePage /> },
              { path: '/holidays', element: <HolidaysPage /> },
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
