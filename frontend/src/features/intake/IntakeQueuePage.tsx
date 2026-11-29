import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Badge, Card, EmptyState, ErrorBanner, PageHeader, Skeleton } from '../../components/ui';
import { api, type Page } from '../../lib/api';
import { formatDateTime } from '../../lib/format';
import type { IntakeSubmission } from '../students/api';

const TABS = ['PENDING', 'DUPLICATE', 'APPROVED', 'REJECTED'] as const;

export function IntakeQueuePage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<(typeof TABS)[number]>('PENDING');
  const list = useQuery({
    queryKey: ['intake', tab],
    queryFn: ({ signal }) =>
      api.get<Page<IntakeSubmission>>('/intake', { status: tab, limit: 50 }, signal),
    placeholderData: keepPreviousData,
  });

  return (
    <section>
      <PageHeader title={t('intake.title')} />
      <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto rounded-xl bg-slate-200 p-1">
        {TABS.map((value) => (
          <button
            key={value}
            role="tab"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={`min-h-11 flex-1 rounded-lg px-3 text-sm font-semibold whitespace-nowrap ${
              tab === value ? 'bg-white text-indigo-800 shadow' : 'text-slate-700'
            }`}
          >
            {t(`intake.status.${value}`)}
          </button>
        ))}
      </div>
      {list.isPending && <Skeleton />}
      {list.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void list.refetch()} />
      )}
      {list.data?.items.length === 0 && <EmptyState title={t('intake.empty')} />}
      <ul className="space-y-2">
        {list.data?.items.map((item) => (
          <li key={item.id}>
            <Link to={`/intake/${item.id}`} className="block">
              <Card className="hover:border-indigo-300">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-semibold">{item.normalized.full_name || '—'}</p>
                    <p className="text-sm text-slate-600">
                      {item.normalized.class_label ?? item.normalized.class_text ?? '—'} ·{' '}
                      {t('students.fatherShort')} {item.normalized.father_name}
                    </p>
                    <p className="text-xs text-slate-500">{formatDateTime(item.submitted_at)}</p>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    {item.validation_errors.length > 0 && (
                      <Badge tone="red">
                        {t('intake.problems', { count: item.validation_errors.length })}
                      </Badge>
                    )}
                    {item.duplicate_student_ids.length > 0 && (
                      <Badge tone="amber">{t('intake.maybeDuplicate')}</Badge>
                    )}
                  </div>
                </div>
              </Card>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
