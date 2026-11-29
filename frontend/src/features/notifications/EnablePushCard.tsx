import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useToast } from '../../components/toast';
import { Button, Card } from '../../components/ui';
import { currentPushState, enablePush, type PushState } from '../../lib/push';

/** Asks for push permission only after a tap (required on iOS, brief §8.11). */
export function EnablePushCard() {
  const { t } = useTranslation();
  const toast = useToast();
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    void currentPushState().then((s) => {
      if (alive) setState(s);
    });
    return () => {
      alive = false;
    };
  }, []);

  if (state === null || state === 'enabled' || state === 'unsupported') return null;

  const enable = async () => {
    setBusy(true);
    try {
      const next = await enablePush();
      setState(next);
      if (next === 'enabled') toast.show(t('push.enabled'));
      if (next === 'server-disabled') toast.show(t('push.serverDisabled'), 'info');
    } catch {
      toast.show(t('push.failed'), 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="border-indigo-200 bg-indigo-50">
      <p className="font-semibold">{t('push.title')}</p>
      {state === 'ios-needs-install' ? (
        <p className="mt-1 text-sm text-slate-700">{t('push.iosInstallFirst')}</p>
      ) : state === 'denied' ? (
        <p className="mt-1 text-sm text-slate-700">{t('push.denied')}</p>
      ) : state === 'server-disabled' ? (
        <p className="mt-1 text-sm text-slate-700">{t('push.serverDisabled')}</p>
      ) : (
        <>
          <p className="mt-1 text-sm text-slate-700">{t('push.why')}</p>
          <Button className="mt-3" busy={busy} onClick={() => void enable()}>
            {t('push.enable')}
          </Button>
        </>
      )}
    </Card>
  );
}
