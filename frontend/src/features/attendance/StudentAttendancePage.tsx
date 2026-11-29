import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { useToast } from '../../components/toast';
import { Button, Card, ErrorBanner, Notice, PageHeader, Skeleton } from '../../components/ui';
import { api } from '../../lib/api';
import { currentMonthIST, formatDate, formatMonth } from '../../lib/format';
import { useAuth, useMe } from '../auth/useAuth';
import { cellStyle, shiftMonth, type StudentReport, type Summary } from './api';

const WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export function SummaryCards({ summary }: { summary: Summary }) {
  const { t } = useTranslation();
  return (
    <div className="grid grid-cols-3 gap-2 text-center">
      <Card className="p-3">
        <p className="text-2xl font-bold">
          {summary.percentage === null ? '—' : `${String(summary.percentage)}%`}
        </p>
        <p className="text-xs text-slate-600">{t('attendance.percentage')}</p>
      </Card>
      <Card className="p-3">
        <p className="text-2xl font-bold">{summary.present + summary.half_day / 2}</p>
        <p className="text-xs text-slate-600">
          {t('attendance.attendedOf', { total: summary.working_days })}
        </p>
      </Card>
      <Card className="p-3">
        <p className="text-2xl font-bold">{summary.absent}</p>
        <p className="text-xs text-slate-600">{t('attendance.absentDays')}</p>
      </Card>
      <p className="col-span-3 text-xs text-slate-600">
        {t('attendance.breakdown', {
          leave: summary.leave,
          half: summary.half_day,
          unmarked: summary.not_marked,
        })}
      </p>
    </div>
  );
}

export function StudentAttendancePage() {
  const { t } = useTranslation();
  const me = useMe();
  const { studentId } = useAuth();
  const toast = useToast();
  const [params] = useSearchParams();
  const [month, setMonth] = useState(params.get('month') ?? currentMonthIST());
  const [downloading, setDownloading] = useState(false);
  const child = me.students.find((s) => s.id === studentId);

  const report = useQuery({
    queryKey: ['attendance-report', studentId, month],
    queryFn: ({ signal }) =>
      api.get<StudentReport>(`/attendance/students/${studentId ?? ''}/report`, { month }, signal),
    enabled: Boolean(studentId),
  });

  const downloadPdf = async () => {
    setDownloading(true);
    const tab = window.open('', '_blank');
    try {
      const blob = await api.get<Blob>(`/attendance/students/${studentId ?? ''}/report`, {
        month,
        format: 'pdf',
      });
      const url = URL.createObjectURL(blob);
      if (tab) tab.location.href = url;
      else window.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      tab?.close();
      toast.show(t('common.unexpectedError'), 'error');
    } finally {
      setDownloading(false);
    }
  };

  if (!child) return <Notice>{t('home.noChildLinked')}</Notice>;
  const data = report.data;
  const leading = data ? (new Date(`${data.month}-01T00:00:00Z`).getUTCDay() + 6) % 7 : 0;

  return (
    <section className="space-y-4">
      <PageHeader title={t('attendance.of', { name: child.full_name })} />
      <div className="flex items-center justify-between">
        <Button
          variant="secondary"
          aria-label={t('common.previous')}
          onClick={() => setMonth(shiftMonth(month, -1))}
        >
          ‹
        </Button>
        <p className="font-semibold">{formatMonth(month)}</p>
        <Button
          variant="secondary"
          aria-label={t('common.next')}
          disabled={month >= currentMonthIST()}
          onClick={() => setMonth(shiftMonth(month, 1))}
        >
          ›
        </Button>
      </div>
      {report.isPending && <Skeleton lines={4} />}
      {report.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void report.refetch()} />
      )}
      {data && (
        <>
          <SummaryCards summary={data.summary} />
          <Card className="p-3">
            <div className="grid grid-cols-7 gap-1 text-center text-xs">
              {WEEK.map((d) => (
                <div key={d} className="py-1 font-semibold text-slate-500">
                  {d}
                </div>
              ))}
              {Array.from({ length: leading }, (_, i) => (
                <div key={`blank-${String(i)}`} />
              ))}
              {data.days.map((d) => (
                <div
                  key={d.date}
                  role="img"
                  aria-label={`${formatDate(d.date)}: ${
                    d.status
                      ? t(`attendance.status.${d.status}`)
                      : d.off && d.in_range
                        ? d.off
                        : t('attendance.notMarked')
                  }`}
                  className={`flex aspect-square flex-col items-center justify-center rounded-md ${
                    d.status
                      ? cellStyle[d.status]
                      : d.off && d.in_range
                        ? 'bg-slate-100 text-slate-500'
                        : 'text-slate-400'
                  }`}
                >
                  <span className="font-semibold">{Number(d.date.slice(8))}</span>
                  <span className="text-[10px]">
                    {d.status
                      ? t(`attendance.short.${d.status}`)
                      : d.off && d.in_range
                        ? t('attendance.offShort')
                        : ''}
                  </span>
                </div>
              ))}
            </div>
          </Card>
          <Button variant="secondary" block busy={downloading} onClick={() => void downloadPdf()}>
            {t('attendance.downloadReport')}
          </Button>
        </>
      )}
    </section>
  );
}
