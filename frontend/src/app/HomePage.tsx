import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Card } from '../components/ui';
import { Icon, type IconName } from '../components/icons';
import { useMe } from '../features/auth/useAuth';

interface QuickLink {
  to: string;
  labelKey: string;
  icon: IconName;
}

const HM_LINKS: QuickLink[] = [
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
      {me.role === 'HEADMASTER' && <QuickLinks links={HM_LINKS} />}
    </section>
  );
}
