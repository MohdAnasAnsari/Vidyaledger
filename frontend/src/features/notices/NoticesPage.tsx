import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Badge, Card, EmptyState, ErrorBanner, PageHeader, Skeleton } from '../../components/ui';
import { api } from '../../lib/api';
import { formatDate, formatDateTime } from '../../lib/format';
import { useAuth, useMe } from '../auth/useAuth';
import type { Feed, NoticeType } from './api';

export function TypeBadge({ type }: { type: NoticeType }) {
  const { t } = useTranslation();
  const tone = type === 'ASSIGNMENT' ? 'amber' : type === 'NOTICE' ? 'indigo' : 'green';
  return <Badge tone={tone}>{t(`notices.type.${type}`)}</Badge>;
}

export function NoticesPage() {
  const { t } = useTranslation();
  const me = useMe();
  const { studentId } = useAuth();
  const isStudent = me.role === 'STUDENT';
  const feed = useQuery({
    queryKey: ['notices', isStudent ? studentId : 'staff'],
    queryFn: ({ signal }) =>
      api.get<Feed>(
        '/notices',
        { student_id: isStudent ? studentId : undefined, limit: 50 },
        signal,
      ),
    placeholderData: keepPreviousData,
  });

  return (
    <section>
      <PageHeader
        title={t('nav.notices')}
        action={
          !isStudent ? (
            <Link
              to="/notices/new"
              className="inline-flex min-h-11 items-center rounded-lg bg-indigo-700 px-4 font-medium text-white hover:bg-indigo-800"
            >
              {t('notices.new')}
            </Link>
          ) : feed.data && feed.data.unread > 0 ? (
            <Badge tone="red">{t('notices.unreadCount', { count: feed.data.unread })}</Badge>
          ) : undefined
        }
      />
      {feed.isPending && <Skeleton />}
      {feed.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void feed.refetch()} />
      )}
      {feed.data?.items.length === 0 && <EmptyState title={t('notices.empty')} />}
      <ul className="space-y-2">
        {feed.data?.items.map((n) => (
          <li key={`${n.id}-${n.student_id ?? ''}`}>
            <Link to={`/notices/${n.id}`} className="block">
              <Card
                className={
                  isStudent && !n.read_at
                    ? 'border-indigo-300 bg-indigo-50'
                    : 'hover:border-indigo-300'
                }
              >
                <div className="flex items-start justify-between gap-2">
                  <p className={isStudent && !n.read_at ? 'font-semibold' : 'font-medium'}>
                    {n.title}
                  </p>
                  <TypeBadge type={n.type} />
                </div>
                <p className="text-sm text-slate-600">
                  {n.author_name} · {formatDateTime(n.created_at)}
                  {n.has_file ? ` · 📎 ${t('notices.file')}` : ''}
                </p>
                {n.due_date && (
                  <p className="text-sm text-amber-800">
                    {t('notices.due', { date: formatDate(n.due_date) })}
                  </p>
                )}
                {!isStudent && (
                  <p className="text-sm text-slate-600">
                    {t('notices.readCount', { read: n.read_count, total: n.recipient_count })}
                  </p>
                )}
              </Card>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
