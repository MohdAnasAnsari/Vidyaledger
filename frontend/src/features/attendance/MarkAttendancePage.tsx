import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { useToast } from '../../components/toast';
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Notice,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { formatDate, todayIST } from '../../lib/format';
import { useClasses } from '../academics/api';
import { useMe } from '../auth/useAuth';
import { STATUSES, statusStyle, type AttendanceStatus, type Roster } from './api';

/** Class + date picker; the register below remounts whenever fresh data arrives. */
export function MarkAttendancePage() {
  const { t } = useTranslation();
  const me = useMe();
  const isHM = me.role === 'HEADMASTER';
  const classes = useClasses({ mine: !isHM });
  const [params] = useSearchParams();
  const [classId, setClassId] = useState(params.get('class') ?? '');
  const [day, setDay] = useState(todayIST());
  const effectiveClass = classId || classes.data?.[0]?.id || '';

  const roster = useQuery({
    queryKey: ['roster', effectiveClass, day],
    queryFn: ({ signal }) =>
      api.get<Roster>('/attendance/students', { class_id: effectiveClass, date: day }, signal),
    enabled: Boolean(effectiveClass),
  });

  return (
    <section className="space-y-4">
      <PageHeader title={t('attendance.mark')} />
      <div className="grid grid-cols-2 gap-3">
        <Field label={t('students.class')}>
          {(id) => (
            <Select id={id} value={effectiveClass} onChange={(e) => setClassId(e.target.value)}>
              {classes.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t('attendance.date')}>
          {(id) => (
            <Input
              id={id}
              type="date"
              max={todayIST()}
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          )}
        </Field>
      </div>
      {classes.data?.length === 0 && <Notice>{t('notices.noClasses')}</Notice>}
      {roster.isPending && effectiveClass && <Skeleton />}
      {roster.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void roster.refetch()} />
      )}
      {roster.data && (
        <Register
          key={`${effectiveClass}|${day}|${String(roster.dataUpdatedAt)}`}
          roster={roster.data}
          canOverride={isHM}
        />
      )}
    </section>
  );
}

/** One-tap marking (default PRESENT, mark exceptions), saved in one request (brief §8.7).
 * Marks stay on screen if saving fails, with a retry (brief §9). */
function Register({ roster, canOverride }: { roster: Roster; canOverride: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [marks, setMarks] = useState<Record<string, AttendanceStatus>>(() =>
    Object.fromEntries(roster.rows.map((r) => [r.student_id, r.status ?? 'PRESENT'])),
  );
  const [override, setOverride] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: () =>
      api.post<{ created: number; changed: number }>('/attendance/students/bulk', {
        class_id: roster.class_id,
        date: roster.date,
        entries: Object.entries(marks).map(([student_id, status]) => ({ student_id, status })),
        override_holiday: override,
      }),
    onSuccess: async () => {
      toast.show(t('attendance.saved'));
      await queryClient.invalidateQueries({ queryKey: ['roster', roster.class_id, roster.date] });
    },
    onError: (e) => setFailed(e instanceof ApiError ? e.message : t('attendance.saveFailed')),
  });

  const notPresent = Object.values(marks).filter((s) => s !== 'PRESENT').length;

  return (
    <>
      {roster.off_reason && (
        <Notice>
          {t('attendance.offDay', { reason: roster.off_reason, date: formatDate(roster.date) })}
          {canOverride && (
            <label className="mt-2 flex min-h-11 items-center gap-2">
              <input
                type="checkbox"
                className="h-5 w-5"
                checked={override}
                onChange={(e) => setOverride(e.target.checked)}
              />
              {t('attendance.overrideHoliday')}
            </label>
          )}
        </Notice>
      )}
      {!roster.editable && <Notice>{t('attendance.readOnly')}</Notice>}
      {roster.rows.length === 0 ? (
        <EmptyState title={t('attendance.noStudents')} />
      ) : (
        <>
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm text-slate-700">
              {t('attendance.exceptions', { count: notPresent, total: roster.rows.length })}
            </p>
            <Button
              variant="secondary"
              disabled={!roster.editable}
              onClick={() =>
                setMarks(Object.fromEntries(roster.rows.map((r) => [r.student_id, 'PRESENT'])))
              }
            >
              {t('attendance.allPresent')}
            </Button>
          </div>
          <ul className="space-y-2">
            {roster.rows.map((row) => (
              <Card as="li" key={row.student_id} className="p-3">
                <p className="font-medium">
                  {row.roll_no !== null && (
                    <span className="text-slate-500">#{String(row.roll_no)} </span>
                  )}
                  {row.full_name}
                </p>
                <div
                  role="radiogroup"
                  aria-label={row.full_name}
                  className="mt-2 grid grid-cols-4 gap-1"
                >
                  {STATUSES.map((status) => {
                    const active = marks[row.student_id] === status;
                    return (
                      <button
                        key={status}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        aria-label={t(`attendance.status.${status}`)}
                        disabled={!roster.editable}
                        onClick={() => setMarks({ ...marks, [row.student_id]: status })}
                        className={`min-h-11 rounded-lg text-sm font-semibold ring-1 ring-slate-300 disabled:opacity-60 ${
                          active ? statusStyle[status] : 'bg-white text-slate-700'
                        }`}
                      >
                        {t(`attendance.short.${status}`)}
                      </button>
                    );
                  })}
                </div>
              </Card>
            ))}
          </ul>
          {failed && (
            <div
              role="alert"
              className="rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-red-900"
            >
              <p>{failed}</p>
              <p className="text-sm">{t('attendance.keptLocally')}</p>
            </div>
          )}
          <Button
            block
            disabled={!roster.editable}
            busy={save.isPending}
            onClick={() => {
              setFailed(null);
              save.mutate();
            }}
          >
            {failed ? t('server.retry') : t('attendance.save')}
          </Button>
        </>
      )}
    </>
  );
}
