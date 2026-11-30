import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router';
import { useToast } from '../../components/toast';
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { api } from '../../lib/api';
import { downloadFile } from '../../lib/download';
import { formatINR, formatMonth, todayIST } from '../../lib/format';
import { useClasses } from '../academics/api';
import { useMe } from '../auth/useAuth';
import type { Defaulters } from './api';

const MONTH_CHOICES = [1, 2, 3, 6];
const PAGE = 50;

export function DefaultersPage() {
  const { t } = useTranslation();
  const me = useMe();
  const toast = useToast();
  const [params] = useSearchParams();
  const classes = useClasses();
  const [months, setMonths] = useState(Number(params.get('months') ?? 1) || 1);
  const [classId, setClassId] = useState('');
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);
  const query = { older_than_months: months, class_id: classId || undefined };

  const list = useQuery({
    queryKey: ['defaulters', months, classId, page],
    queryFn: ({ signal }) =>
      api.get<Defaulters>('/reports/defaulters', { ...query, page, limit: PAGE }, signal),
    placeholderData: keepPreviousData,
  });
  const data = list.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;

  const exportCsv = async () => {
    setExporting(true);
    try {
      await downloadFile('/exports/defaulters.csv', `defaulters-${todayIST()}.csv`, query);
    } catch {
      toast.show(t('common.unexpectedError'), 'error');
    } finally {
      setExporting(false);
    }
  };

  return (
    <section className="space-y-4">
      <PageHeader
        title={t('defaulters.title')}
        action={
          me.role === 'HEADMASTER' ? (
            <Button variant="secondary" busy={exporting} onClick={() => void exportCsv()}>
              {t('reports.csv')}
            </Button>
          ) : undefined
        }
      />
      <div className="grid grid-cols-2 gap-3">
        <Field label={t('defaulters.olderThan')}>
          {(id) => (
            <Select
              id={id}
              value={months}
              onChange={(e) => {
                setMonths(Number(e.target.value));
                setPage(1);
              }}
            >
              {MONTH_CHOICES.map((m) => (
                <option key={m} value={m}>
                  {t('defaulters.months', { count: m })}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t('students.class')}>
          {(id) => (
            <Select
              id={id}
              value={classId}
              onChange={(e) => {
                setClassId(e.target.value);
                setPage(1);
              }}
            >
              <option value="">{t('defaulters.allClasses')}</option>
              {classes.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      {list.isPending && <Skeleton lines={4} />}
      {list.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void list.refetch()} />
      )}
      {data && (
        <>
          <Card>
            <p className="text-sm text-slate-600">
              {t('defaulters.summary', { count: data.total })}
            </p>
            <p className="text-xl font-bold text-red-700">{formatINR(data.total_pending_paise)}</p>
          </Card>
          {data.items.length === 0 ? (
            <EmptyState title={t('defaulters.none')} />
          ) : (
            <ul className="space-y-2">
              {data.items.map((d) => (
                <li key={d.student_id}>
                  <Link to={`/students/${d.student_id}?tab=fees`} className="block">
                    <Card className="hover:border-indigo-300">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate font-semibold">{d.full_name}</p>
                          <p className="truncate text-sm text-slate-600">
                            {d.class_label}
                            {d.roll_no !== null && ` · #${String(d.roll_no)}`} · {d.father_name}
                          </p>
                        </div>
                        <p className="shrink-0 font-semibold text-red-700">
                          {formatINR(d.pending_paise)}
                        </p>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        {t('defaulters.since', {
                          month: formatMonth(d.oldest_month),
                          count: d.open_months,
                        })}
                      </p>
                    </Card>
                  </Link>
                  <a
                    href={`tel:+91${d.father_phone}`}
                    className="mt-1 inline-flex min-h-11 items-center px-1 text-sm font-medium text-indigo-700"
                  >
                    {t('defaulters.call', { name: d.father_name })}
                  </a>
                </li>
              ))}
            </ul>
          )}
          {pages > 1 && (
            <div className="flex items-center justify-between">
              <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                {t('common.previous')}
              </Button>
              <span className="text-sm text-slate-600">{t('common.pageOf', { page, pages })}</span>
              <Button
                variant="secondary"
                disabled={page >= pages}
                onClick={() => setPage(page + 1)}
              >
                {t('common.next')}
              </Button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
