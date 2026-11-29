import { useTranslation } from 'react-i18next';
import { Outlet } from 'react-router';
import { otherLanguage } from '../lib/i18n';

export function AppShell() {
  const { t, i18n } = useTranslation();
  const next = otherLanguage(i18n.language);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-10 bg-indigo-700 pt-[env(safe-area-inset-top)] text-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-2">
          <div className="flex min-w-0 items-center gap-2">
            <img src="/logo.svg" alt="" width={32} height={32} className="h-8 w-8 rounded-lg" />
            <span className="truncate text-lg font-semibold">{t('app.name')}</span>
          </div>
          <button
            type="button"
            lang={next}
            onClick={() => void i18n.changeLanguage(next)}
            className="min-h-11 min-w-11 rounded-lg px-3 text-sm font-medium ring-1 ring-white/50 hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
          >
            {t('language.switchTo')}
          </button>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pt-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
        <Outlet />
      </main>
    </div>
  );
}
