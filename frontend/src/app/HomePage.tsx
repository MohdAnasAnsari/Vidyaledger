import { useTranslation } from 'react-i18next';
import { ServerStatus } from '../features/health/ServerStatus';

export function HomePage() {
  const { t } = useTranslation();

  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-bold">{t('home.welcome')}</h1>
      <p className="text-slate-700">{t('app.tagline')}</p>
      <ServerStatus />
      <p className="text-sm text-slate-600">{t('home.intro')}</p>
    </section>
  );
}
