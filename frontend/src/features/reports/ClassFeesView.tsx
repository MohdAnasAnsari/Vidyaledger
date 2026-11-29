import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import {
  Badge,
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
import { currentMonthIST, formatINR, formatMonth } from '../../lib/format';
import { useClasses } from '../academics/api';
import { shiftMonth } from '../attendance/api';
import type { ClassFees, FeeViewStatus } from './api';

const FILTERS: (FeeViewStatus | '')[] = ['', 'DUE', 'PARTIAL', 'PAID', 'NONE', 'WAIVED'];
const tones: Record<FeeViewStatus, 'green' | 'amber' | 'red' | 'slate'> = {
  PAID: 'green',
  PARTIAL: 'amber',
  DUE: 'red',
  WAIVED: 'slate',
  NONE: 'slate',
};
const PAGE = 50;

export function FeeStatusChip({ status }: { status: FeeViewStatus }) {
  const { t } = useTranslation();
  return <Badge tone={tones[status]}>{t(`classFees.status.${status}`)}</Badge>;
}

/** Students of one class with their fee status for one month (brief §8.12: the main screen). */
export function ClassFeesView() {
  const { t } = useTranslation();
  const classes = useClasses();
  const [classId, setClassId] = useState('');
  const [month, setMonth] = useState(currentMonthIST());
  const [status, setStatus] = useState<FeeViewStatus | ''>('');
  const [addedBy, setAddedBy] = useState('');
  const [page, setPage] = useState(1);
  const effectiveClass = classId || classes.data?.[0]?.id || '';

  const view = useQuery({
    queryKey: ['class-fees', effectiveClass, month, status, addedBy, page],
    queryFn: ({ signal }) =>
      api.get<ClassFees>(
        '/reports/class-fees',
        {
          class_id: effectiveClass,
          month,
          status: status || undefined,
          added_by: addedBy || undefined,
          page,
          limit: PAGE,
        },
        signal,
      ),
    enabled: Boolean(effectiveClass),
    placeholderData: keepPreviousData,
  });
  const reset = () => setPage(1);
  const data = view.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        <Field label={t('students.class')}>
          {(id) => (
            <Select
              id={id}
              value={effectiveClass}
              onChange={(e) => {
                setClassId(e.target.value);
                setAddedBy('');
                reset();
              }}
            >
              {classes.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t('classFees.addedBy')}>
          {(id) => (
            <Select
              id={id}
              value={addedBy}
              onChange={(e) => {
                setAddedBy(e.target.value);
                reset();
              }}
            >
              <option value="">{t('classFees.anyone')}</option>
              {data?.added_by_options.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <div className="flex items-center justify-between">
        <Button
          variant="secondary"
          aria-label={t('common.previous')}
          onClick={() => {
            setMonth(shiftMonth(month, -1));
            reset();
          }}
        >
          ‹
        </Button>
        <p className="font-semibold">{formatMonth(month)}</p>
        <Button
          variant="secondary"
          aria-label={t('common.next')}
          disabled={month >= currentMonthIST()}
          onClick={() => {
            setMonth(shiftMonth(month, 1));
            reset();
          }}
        >
          ›
        </Button>
      </div>
      <div
        role="group"
        aria-label={t('classFees.filter')}
        className="flex gap-2 overflow-x-auto pb-1"
      >
        {FILTERS.map((f) => {
          const count = f && data ? (data.summary.counts[f] ?? 0) : data?.summary.students;
          return (
            <button
              key={f || 'all'}
              type="button"
              aria-pressed={status === f}
              onClick={() => {
                setStatus(f);
                reset();
              }}
              className={`min-h-11 shrink-0 rounded-full px-3 text-sm font-medium ring-1 ${
                status === f
                  ? 'bg-indigo-700 text-white ring-indigo-700'
                  : 'bg-white text-slate-700 ring-slate-300'
              }`}
            >
              {f ? t(`classFees.status.${f}`) : t('classFees.all')}
              {count !== undefined && ` · ${String(count)}`}
            </button>
          );
        })}
      </div>
      {classes.data?.length === 0 && <EmptyState title={t('notices.noClasses')} />}
      {view.isPending && effectiveClass && <Skeleton lines={4} />}
      {view.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void view.refetch()} />
      )}
      {data && (
        <>
          <Card className="grid grid-cols-3 gap-2 text-center">
            <div>
              <p className="text-xs text-slate-600">{t('classFees.billed')}</p>
              <p className="font-semibold">{formatINR(data.summary.billed_paise)}</p>
            </div>
            <div>
              <p className="text-xs text-slate-600">{t('classFees.collected')}</p>
              <p className="font-semibold text-emerald-700">{formatINR(data.summary.paid_paise)}</p>
            </div>
            <div>
              <p className="text-xs text-slate-600">{t('classFees.balance')}</p>
              <p className="font-semibold text-red-700">{formatINR(data.summary.balance_paise)}</p>
            </div>
          </Card>
          {data.items.length === 0 ? (
            <EmptyState title={t('classFees.empty')} />
          ) : (
            <ul className="space-y-2">
              {data.items.map((row) => (
                <li key={row.student_id}>
                  <Link to={`/students/${row.student_id}/fees`} className="block">
                    <Card className="hover:border-indigo-300">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate font-semibold">
                            {row.roll_no !== null && (
                              <span className="text-slate-500">#{String(row.roll_no)} </span>
                            )}
                            {row.full_name}
                          </p>
                          <p className="truncate text-sm text-slate-600">
                            {t('students.fatherShort')} {row.father_name}
                            {row.student_status === 'LEFT' && ` · ${t('classFees.left')}`}
                          </p>
                        </div>
                        <FeeStatusChip status={row.status} />
                      </div>
                      {row.status !== 'NONE' && (
                        <p className="mt-1 text-sm text-slate-700">
                          {t('classFees.line', {
                            amount: formatINR(row.amount_paise),
                            paid: formatINR(row.paid_paise),
                          })}
                        </p>
                      )}
                      <div className="mt-1 flex flex-wrap justify-between gap-x-2 text-xs text-slate-600">
                        <span>
                          {row.total_pending_paise > 0
                            ? t('classFees.totalPending', {
                                amount: formatINR(row.total_pending_paise),
                              })
                            : t('classFees.nothingPending')}
                        </span>
                        {row.added_by_name && (
                          <span>{t('classFees.addedByName', { name: row.added_by_name })}</span>
                        )}
                      </div>
                    </Card>
                  </Link>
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
    </div>
  );
}

export function ClassFeesPage() {
  const { t } = useTranslation();
  return (
    <section className="space-y-4">
      <PageHeader title={t('classFees.title')} />
      <ClassFeesView />
    </section>
  );
}
