import type { IconName } from '../components/icons';
import type { Me, Role } from '../features/auth/types';

export interface NavItem {
  to: string;
  labelKey: string;
  icon: IconName;
  roles: Role[];
  /** Hidden when this school feature flag is off (brief §4). */
  feature?: string;
}

const ALL: Role[] = ['STUDENT', 'TEACHER', 'HEADMASTER'];
const STAFF: Role[] = ['TEACHER', 'HEADMASTER'];

/** Bottom navigation: at most 5 tabs per role (brief §11). Order matters. */
export const BOTTOM_NAV: NavItem[] = [
  { to: '/', labelKey: 'nav.home', icon: 'home', roles: ALL },
  { to: '/students', labelKey: 'nav.students', icon: 'users', roles: STAFF },
  { to: '/fees', labelKey: 'nav.fees', icon: 'rupee', roles: ['STUDENT', 'HEADMASTER'] },
  {
    to: '/attendance',
    labelKey: 'nav.attendance',
    icon: 'calendar',
    roles: ['STUDENT', 'TEACHER'],
    feature: 'attendance_students',
  },
  { to: '/notices', labelKey: 'nav.notices', icon: 'megaphone', roles: ALL, feature: 'notices' },
  { to: '/more', labelKey: 'nav.more', icon: 'more', roles: ALL },
];

/** Paths whose screens exist; tabs for later milestones stay hidden until they land. */
export const AVAILABLE_PATHS = new Set<string>([
  '/',
  '/more',
  '/students',
  '/fees',
  '/attendance',
  '/notices',
]);

export function navFor(me: Me): NavItem[] {
  return BOTTOM_NAV.filter(
    (item) =>
      AVAILABLE_PATHS.has(item.to) &&
      item.roles.includes(me.role) &&
      (!item.feature || me.feature_flags[item.feature]),
  ).slice(0, 5);
}

export interface MoreLink {
  to: string;
  labelKey: string;
  roles: Role[];
  feature?: string;
}

/** Secondary destinations that don't fit the 5-tab bottom bar. Extended per milestone. */
export const MORE_LINKS: MoreLink[] = [
  {
    to: '/notifications',
    labelKey: 'notifications.title',
    roles: ['STUDENT', 'TEACHER', 'HEADMASTER'],
  },
  { to: '/students/new', labelKey: 'students.add', roles: ['TEACHER', 'HEADMASTER'] },
  {
    to: '/intake',
    labelKey: 'intake.title',
    roles: ['TEACHER', 'HEADMASTER'],
    feature: 'google_form_intake',
  },
  {
    to: '/attendance',
    labelKey: 'attendance.mark',
    roles: ['HEADMASTER'],
    feature: 'attendance_students',
  },
  {
    to: '/attendance/mine',
    labelKey: 'attendance.mine',
    roles: ['TEACHER'],
    feature: 'attendance_teachers',
  },
  {
    to: '/attendance/teachers',
    labelKey: 'attendance.teachers',
    roles: ['HEADMASTER'],
    feature: 'attendance_teachers',
  },
  { to: '/holidays', labelKey: 'attendance.holidays', roles: ['HEADMASTER'] },
  { to: '/class-fees', labelKey: 'classFees.title', roles: ['TEACHER', 'HEADMASTER'] },
  { to: '/defaulters', labelKey: 'defaulters.title', roles: ['TEACHER', 'HEADMASTER'] },
  { to: '/teacher-payments', labelKey: 'payroll.title', roles: ['HEADMASTER'], feature: 'payroll' },
  { to: '/my-payments', labelKey: 'payroll.mine', roles: ['TEACHER'], feature: 'payroll' },
  {
    to: '/payment-claims',
    labelKey: 'upi.claims',
    roles: ['HEADMASTER'],
    feature: 'upi_pay_link',
  },
  { to: '/exports', labelKey: 'reports.exports', roles: ['HEADMASTER'] },
  { to: '/academics', labelKey: 'more.academics', roles: ['HEADMASTER'] },
  { to: '/teachers', labelKey: 'more.teachers', roles: ['HEADMASTER'] },
  { to: '/settings', labelKey: 'more.settingsAndLogo', roles: ['HEADMASTER'] },
  { to: '/audit-log', labelKey: 'more.auditLog', roles: ['HEADMASTER'] },
  { to: '/change-secret', labelKey: 'more.changePassword', roles: ['TEACHER', 'HEADMASTER'] },
  { to: '/change-secret', labelKey: 'more.changePin', roles: ['STUDENT'] },
  { to: '/select-student', labelKey: 'select.switch', roles: ['STUDENT'] },
];
