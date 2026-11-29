import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { Button, Card, EmptyState, ErrorBanner, PageHeader, Skeleton } from '../../components/ui';
import { api } from '../../lib/api';
import { formatDateTime } from '../../lib/format';
import type { AppNotification, Inbox } from './api';
import { EnablePushCard } from './EnablePushCard';

export function NotificationsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const inbox = useQuery({
    queryKey: ['notifications', 'list'],
    queryFn: ({ signal }) => api.get<Inbox>('/notifications', { limit: 50 }, signal),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['notifications'] });
  const readAll = useMutation({
    mutationFn: () => api.post('/notifications/read-all'),
    onSuccess: refresh,
  });

  const open = async (item: AppNotification) => {
    if (!item.read_at) {
      await api.post(`/notifications/${item.id}/read`);
      await refresh();
    }
    if (item.deep_link) void navigate(item.deep_link);
  };

  return (
    <section className="space-y-4">
      <PageHeader
        title={t('notifications.title')}
        action={
          inbox.data && inbox.data.unread > 0 ? (
            <Button variant="secondary" busy={readAll.isPending} onClick={() => readAll.mutate()}>
              {t('notifications.readAll')}
            </Button>
          ) : undefined
        }
      />
      <EnablePushCard />
      {inbox.isPending && <Skeleton />}
      {inbox.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void inbox.refetch()} />
      )}
      {inbox.data?.items.length === 0 && <EmptyState title={t('notifications.empty')} />}
      <ul className="space-y-2">
        {inbox.data?.items.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className="block w-full text-left"
              onClick={() => void open(item)}
            >
              <Card className={item.read_at ? '' : 'border-indigo-300 bg-indigo-50'}>
                <div className="flex items-start justify-between gap-2">
                  <p className={item.read_at ? 'font-medium' : 'font-semibold'}>{item.title}</p>
                  {!item.read_at && (
                    <span
                      className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full bg-indigo-600"
                      aria-label={t('notifications.unread')}
                    />
                  )}
                </div>
                <p className="text-sm text-slate-700">{item.body}</p>
                <p className="mt-1 text-xs text-slate-500">{formatDateTime(item.created_at)}</p>
              </Card>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
