import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Card } from '../../components/ui';
import { isIOS, isStandalone } from '../../lib/push';

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

/** Android/desktop Chrome: real install button. iOS Safari: "Share → Add to Home Screen". */
export function InstallAppCard() {
  const { t } = useTranslation();
  const [deferred, setDeferred] = useState<BeforeInstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(isStandalone);

  useEffect(() => {
    const onPrompt = (event: Event) => {
      event.preventDefault();
      setDeferred(event as BeforeInstallPromptEvent);
    };
    const onInstalled = () => setInstalled(true);
    window.addEventListener('beforeinstallprompt', onPrompt);
    window.addEventListener('appinstalled', onInstalled);
    return () => {
      window.removeEventListener('beforeinstallprompt', onPrompt);
      window.removeEventListener('appinstalled', onInstalled);
    };
  }, []);

  if (installed) return null;
  if (isIOS()) {
    return (
      <Card>
        <p className="font-semibold">{t('install.title')}</p>
        <p className="mt-1 text-sm text-slate-700">{t('install.ios')}</p>
      </Card>
    );
  }
  if (!deferred) return null;
  return (
    <Card>
      <p className="font-semibold">{t('install.title')}</p>
      <p className="mt-1 text-sm text-slate-700">{t('install.why')}</p>
      <Button
        className="mt-3"
        onClick={() => {
          void deferred.prompt();
          void deferred.userChoice.then(() => setDeferred(null));
        }}
      >
        {t('install.button')}
      </Button>
    </Card>
  );
}
