import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Card, ErrorBanner, Skeleton } from '../../components/ui';
import { api } from '../../lib/api';
import { formatINR, formatMonth } from '../../lib/format';
import type { Dashboard } from './api';

function Tile({ to, label, children }: { to: string; label: string; children: ReactNode }) {
  return (
    <Link to={to} className="block">
      <Card className="h-full hover:border-indigo-300">
        <p className="text-sm text-slate-600">{label}</p>
        {children}
      </Card>
    </Link>
  );
}

/** HM home: this month collected vs pending, defaulters, today's attendance (brief §8.12). */
export function HmDashboard() {
  const { t } = useTranslation();
  const query = useQuery({
    queryKey: ['dashboard'],
    queryFn: ({ signal }) => api.get<Dashboard>('/reports/dashboard', undefined, signal),
  });
  if (query.isPending) return <Skeleton lines={4} />;
  if (query.isError)
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void query.refetch()} />;
  const d = query.data;
  const billed = d.fees.billed_paise;
  const share = billed > 0 ? Math.round((100 * d.fees.collected_paise) / billed) : 0;

  return (
    <div className="space-y-3">
      <Link to="/fees" className="block">
        <Card className="hover:border-indigo-300">
          <p className="text-sm text-slate-600">
            {t('dashboard.feesFor', { month: formatMonth(d.month) })}
          </p>
          <div className="mt-1 flex items-baseline justify-between gap-2">
            <p className="text-xl font-bold text-emerald-700">
              {formatINR(d.fees.collected_paise)}
            </p>
            <p className="text-sm text-slate-700">
              {t('dashboard.pendingOf', { pending: formatINR(d.fees.pending_paise) })}
            </p>
          </div>
          <div
            className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200"
            role="progressbar"
            aria-label={t('dashboard.collectedShare')}
            aria-valuenow={share}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div className="h-full bg-emerald-600" style={{ width: `${String(share)}%` }} />
          </div>
          <p className="mt-2 text-xs text-slate-600">
            {t('dashboard.receivedAndOutstanding', {
              received: formatINR(d.fees.received_paise),
              outstanding: formatINR(d.fees.outstanding_paise),
            })}
          </p>
        </Card>
      </Link>
      <div className="grid grid-cols-2 gap-3">
        <Tile
          to={`/defaulters?months=${String(d.defaulter_months)}`}
          label={t('dashboard.defaulters')}
        >
          <p className={`text-2xl font-bold ${d.defaulters > 0 ? 'text-red-700' : ''}`}>
            {d.defaulters}
          </p>
          <p className="text-xs text-slate-600">{t('dashboard.defaultersHint')}</p>
        </Tile>
        {d.attendance_today && (
          <Tile to="/attendance" label={t('dashboard.attendanceToday')}>
            <p className="text-2xl font-bold">
              {d.attendance_today.percentage === null
                ? '—'
                : `${String(d.attendance_today.percentage)}%`}
            </p>
            <p className="text-xs text-slate-600">
              {d.attendance_today.off_reason ??
                t('dashboard.classesMarked', {
                  marked: d.attendance_today.classes_marked,
                  total: d.attendance_today.classes_total,
                })}
            </p>
          </Tile>
        )}
        {d.teachers_today && (
          <Tile to="/attendance/teachers" label={t('dashboard.teachersToday')}>
            <p className="text-2xl font-bold">
              {d.teachers_today.marked}/{d.teachers_today.total}
            </p>
            <p className="text-xs text-slate-600">{t('dashboard.teachersHint')}</p>
          </Tile>
        )}
        {d.pending_claims !== null && (
          <Tile to="/payment-claims" label={t('dashboard.claims')}>
            <p className={`text-2xl font-bold ${d.pending_claims > 0 ? 'text-amber-700' : ''}`}>
              {d.pending_claims}
            </p>
            <p className="text-xs text-slate-600">{t('dashboard.claimsHint')}</p>
          </Tile>
        )}
      </div>
    </div>
  );
}
