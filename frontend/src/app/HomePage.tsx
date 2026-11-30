import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Card } from '../components/ui';
import { Icon, type IconName } from '../components/icons';
import { useAuth, useMe } from '../features/auth/useAuth';
import { CheckInCard } from '../features/attendance/TeacherAttendance';
import { TodayClassesCard } from '../features/attendance/TodayClassesCard';
import { HmDashboard } from '../features/reports/HmDashboard';
import { InstallAppCard } from '../features/notifications/InstallAppCard';

interface QuickLink {
  to: string;
  labelKey: string;
  icon: IconName;
}

const STAFF_LINKS: QuickLink[] = [
  { to: '/attendance', labelKey: 'attendance.mark', icon: 'check' },
  { to: '/students', labelKey: 'nav.students', icon: 'users' },
  { to: '/students/new', labelKey: 'students.add', icon: 'check' },
];

const HM_LINKS: QuickLink[] = [
  ...STAFF_LINKS,
  { to: '/attendance/teachers', labelKey: 'attendance.teachers', icon: 'calendar' },
  { to: '/academics', labelKey: 'more.academics', icon: 'calendar' },
  { to: '/teachers', labelKey: 'more.teachers', icon: 'users' },
  { to: '/settings', labelKey: 'more.settings', icon: 'more' },
  { to: '/audit-log', labelKey: 'more.auditLog', icon: 'check' },
];

export function QuickLinks({ links }: { links: QuickLink[] }) {
  const { t } = useTranslation();
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {links.map((link) => (
        <li key={link.to}>
          <Link
            to={link.to}
            className="flex min-h-20 flex-col justify-between rounded-xl border border-slate-200 bg-white p-3 font-medium text-slate-900 shadow-sm hover:border-indigo-300"
          >
            <Icon name={link.icon} className="h-6 w-6 text-indigo-700" />
            <span>{t(link.labelKey)}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function ChildCard() {
  const { t } = useTranslation();
  const me = useMe();
  const { studentId } = useAuth();
  const child = me.students.find((s) => s.id === studentId);
  if (!child) {
    return <Card>{t('home.noChildLinked')}</Card>;
  }
  return (
    <Card>
      <p className="text-sm text-slate-600">{t('home.yourChild')}</p>
      <p className="text-lg font-semibold">{child.full_name}</p>
      <p className="text-slate-700">
        {child.class_label}
        {child.roll_no !== null && ` · ${t('students.rollShort')} ${String(child.roll_no)}`}
      </p>
      {me.students.length > 1 && (
        <Link
          to="/select-student"
          className="mt-2 inline-flex min-h-11 items-center font-medium text-indigo-700"
        >
          {t('select.switch')}
        </Link>
      )}
    </Card>
  );
}

const LOGO_HINT_KEY = 'vidyaledger.logoHintHidden';

function readHidden(): boolean {
  try {
    return localStorage.getItem(LOGO_HINT_KEY) === '1';
  } catch {
    return false;
  }
}

/** HM only, until a logo is uploaded: where to set the school's logo. */
function LogoSetupCard() {
  const { t } = useTranslation();
  const me = useMe();
  const [hidden, setHidden] = useState(readHidden);
  if (me.school_logo || hidden) return null;
  return (
    <Card className="flex items-start gap-3 border-indigo-200 bg-indigo-50">
      <Icon name="image" className="mt-0.5 h-6 w-6 shrink-0 text-indigo-700" />
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-indigo-950">{t('settings.logoHintTitle')}</p>
        <p className="text-sm text-indigo-900">{t('settings.logoHintText')}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          <Link
            to="/settings#logo"
            className="inline-flex min-h-11 items-center rounded-lg bg-indigo-700 px-4 font-medium text-white hover:bg-indigo-800"
          >
            {t('settings.logoUpload')}
          </Link>
          <button
            type="button"
            className="min-h-11 rounded-lg px-3 font-medium text-indigo-800 hover:bg-indigo-100"
            onClick={() => {
              setHidden(true);
              try {
                localStorage.setItem(LOGO_HINT_KEY, '1');
              } catch {
                // storage blocked: hidden for this visit only
              }
            }}
          >
            {t('settings.logoHintLater')}
          </button>
        </div>
      </div>
    </Card>
  );
}

export function HomePage() {
  const { t } = useTranslation();
  const me = useMe();

  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-bold">
        {t('home.greeting', { name: me.full_name.split(' ')[0] })}
      </h1>
      <Card>
        <p className="text-sm text-slate-600">{t(`roles.${me.role}`)}</p>
        <p className="font-semibold">{me.school.name}</p>
      </Card>
      {me.role === 'STUDENT' && <ChildCard />}
      <InstallAppCard />
      {me.role === 'TEACHER' && <CheckInCard />}
      {me.role === 'TEACHER' && <TodayClassesCard />}
      {me.role === 'HEADMASTER' && <LogoSetupCard />}
      {me.role === 'HEADMASTER' && <HmDashboard />}
      {me.role === 'TEACHER' && <QuickLinks links={STAFF_LINKS} />}
      {me.role === 'HEADMASTER' && <QuickLinks links={HM_LINKS} />}
    </section>
  );
}
