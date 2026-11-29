import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ConfirmDialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import { Button, Card } from '../../components/ui';
import { api } from '../../lib/api';

interface IntakeConfig {
  webhook_path: string;
  secret: string;
}

/** What the HM pastes into the Google Apps Script (docs/DEPLOYMENT.md §4). */
export function IntakeConfigCard() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [reveal, setReveal] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const config = useQuery({
    queryKey: ['intake-config'],
    queryFn: ({ signal }) => api.get<IntakeConfig>('/settings/intake', undefined, signal),
  });
  const rotate = useMutation({
    mutationFn: () => api.post<IntakeConfig>('/settings/intake/rotate'),
    onSuccess: (data) => {
      queryClient.setQueryData(['intake-config'], data);
      setConfirm(false);
      setReveal(true);
      toast.show(t('settings.secretRotated'));
    },
  });
  const copy = (text: string) => {
    void navigator.clipboard.writeText(text).then(() => toast.show(t('common.copied')));
  };
  const url = config.data ? `${window.location.origin}${config.data.webhook_path}` : '';

  return (
    <Card className="space-y-3">
      <h2 className="font-semibold">{t('settings.googleForm')}</h2>
      <p className="text-sm text-slate-700">{t('settings.googleFormHelp')}</p>
      {config.data && (
        <>
          <div>
            <p className="text-sm font-medium">{t('settings.webhookUrl')}</p>
            <p className="font-mono text-sm break-all text-slate-800">{url}</p>
            <Button variant="ghost" onClick={() => copy(url)}>
              {t('common.copy')}
            </Button>
          </div>
          <div>
            <p className="text-sm font-medium">{t('settings.secret')}</p>
            <p className="font-mono text-sm break-all text-slate-800">
              {reveal ? config.data.secret : '•'.repeat(24)}
            </p>
            <div className="flex flex-wrap gap-1">
              <Button variant="ghost" onClick={() => setReveal((r) => !r)}>
                {reveal ? t('settings.hide') : t('settings.show')}
              </Button>
              <Button variant="ghost" onClick={() => copy(config.data.secret)}>
                {t('common.copy')}
              </Button>
              <Button variant="ghost" className="text-red-700" onClick={() => setConfirm(true)}>
                {t('settings.rotate')}
              </Button>
            </div>
          </div>
        </>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={t('settings.rotate')}
        confirmLabel={t('settings.rotate')}
        danger
        busy={rotate.isPending}
        onConfirm={() => rotate.mutate()}
      >
        {t('settings.rotateConfirm')}
      </ConfirmDialog>
    </Card>
  );
}
