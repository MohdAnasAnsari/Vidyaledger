import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Icon } from '../components/icons';
import { Button, Card } from '../components/ui';
import { useAuth, useMe } from '../features/auth/useAuth';
import { otherLanguage } from '../lib/i18n';
import { MORE_LINKS } from './nav';

export function MorePage() {
  const { t, i18n } = useTranslation();
  const me = useMe();
  const { logout } = useAuth();
  const links = MORE_LINKS.filter(
    (l) => l.roles.includes(me.role) && (!l.feature || me.feature_flags[l.feature]),
  );

  return (
    <section className="space-y-4">
      <h1 className="text-xl font-bold">{t('nav.more')}</h1>
      <Card>
        <p className="text-lg font-semibold">{me.full_name}</p>
        <p className="text-slate-700">{t(`roles.${me.role}`)}</p>
        <p className="text-sm text-slate-600">
          {me.phone} · {me.school.name}
        </p>
      </Card>

      <ul className="divide-y divide-slate-200 overflow-hidden rounded-xl border border-slate-200 bg-white">
        {links.map((link) => (
          <li key={link.labelKey}>
            <Link
              to={link.to}
              className="flex min-h-12 items-center justify-between px-4 py-3 font-medium hover:bg-slate-50"
            >
              {t(link.labelKey)}
              <Icon name="chevron" className="h-5 w-5 text-slate-400" />
            </Link>
          </li>
        ))}
        <li>
          <button
            type="button"
            lang={otherLanguage(i18n.language)}
            onClick={() => void i18n.changeLanguage(otherLanguage(i18n.language))}
            className="flex min-h-12 w-full items-center justify-between px-4 py-3 text-left font-medium hover:bg-slate-50"
          >
            {t('language.switchTo')}
            <Icon name="chevron" className="h-5 w-5 text-slate-400" />
          </button>
        </li>
      </ul>

      <Button variant="secondary" block onClick={() => void logout()}>
        {t('more.logout')}
      </Button>
    </section>
  );
}
