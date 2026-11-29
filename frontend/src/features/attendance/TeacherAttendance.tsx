import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { currentMonthIST, formatDate, formatDateTime, formatMonth } from '../../lib/format';
import { useFeature } from '../auth/useAuth';
import {
  STATUSES,
  cellStyle,
  shiftMonth,
  type AttendanceStatus,
  type TeacherDay,
  type TeacherMonth,
} from './api';
import { SummaryCards } from './StudentAttendancePage';

/** Teacher home card: 'Mark present' once a day (server time, brief §8.8). */
export function CheckInCard() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const enabled = useFeature('attendance_teachers');
  const [note, setNote] = useState('');
  const today = useQuery({
    queryKey: ['teacher-today'],
    queryFn: ({ signal }) =>
      api.get<TeacherDay | null>('/attendance/teachers/me/today', undefined, signal),
    enabled,
  });
  const checkIn = useMutation({
    mutationFn: () => api.post<TeacherDay>('/attendance/teachers/check-in'),
    onSuccess: (row) => {
      queryClient.setQueryData(['teacher-today'], row);
      toast.show(t('attendance.checkedIn'));
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });
  const saveNote = useMutation({
    mutationFn: () => api.patch<TeacherDay>('/attendance/teachers/me/note', { note }),
    onSuccess: (row) => {
      queryClient.setQueryData(['teacher-today'], row);
      setNote('');
      toast.show(t('common.saved'));
    },
  });
  if (!enabled) return null;
  const row = today.data;
  return (
    <Card>
      <p className="text-sm text-slate-600">{t('attendance.myToday')}</p>
      {today.isPending ? (
        <Skeleton lines={1} />
      ) : row ? (
        <>
          <p className="text-lg font-semibold text-emerald-700">
            {t('attendance.checkedInAt', { time: formatDateTime(row.check_in_at) })}
          </p>
          {row.note && <p className="text-sm text-slate-700">“{row.note}”</p>}
          <div className="mt-2 flex gap-2">
            <Input
              aria-label={t('attendance.note')}
              placeholder={t('attendance.notePlaceholder')}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
            <Button
              variant="secondary"
              disabled={!note.trim()}
              busy={saveNote.isPending}
              onClick={() => saveNote.mutate()}
            >
              {t('common.save')}
            </Button>
          </div>
        </>
      ) : (
        <Button className="mt-2" block busy={checkIn.isPending} onClick={() => checkIn.mutate()}>
          {t('attendance.markPresent')}
        </Button>
      )}
    </Card>
  );
}

function MonthPicker({ month, onChange }: { month: string; onChange: (m: string) => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center justify-between">
      <Button
        variant="secondary"
        aria-label={t('common.previous')}
        onClick={() => onChange(shiftMonth(month, -1))}
      >
        ‹
      </Button>
      <p className="font-semibold">{formatMonth(month)}</p>
      <Button
        variant="secondary"
        aria-label={t('common.next')}
        disabled={month >= currentMonthIST()}
        onClick={() => onChange(shiftMonth(month, 1))}
      >
        ›
      </Button>
    </div>
  );
}

function DayList({ month, onEdit }: { month: TeacherMonth; onEdit?: (date: string) => void }) {
  const { t } = useTranslation();
  return (
    <ul className="divide-y divide-slate-100">
      {month.days
        .filter(
          (d) =>
            d.date <=
            new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date()),
        )
        .reverse()
        .map((d) => (
          <li key={d.date} className="flex min-h-12 items-center justify-between gap-2 py-1">
            <div>
              <p className="font-medium">{formatDate(d.date)}</p>
              {d.note && <p className="text-xs text-slate-600">“{d.note}”</p>}
            </div>
            <div className="flex items-center gap-2">
              {d.status ? (
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-semibold ${cellStyle[d.status]}`}
                >
                  {t(`attendance.status.${d.status}`)}
                </span>
              ) : d.off ? (
                <Badge>{d.off}</Badge>
              ) : (
                <Badge tone="amber">{t('attendance.notMarked')}</Badge>
              )}
              {onEdit && (
                <Button variant="ghost" onClick={() => onEdit(d.date)}>
                  {t('common.edit')}
                </Button>
              )}
            </div>
          </li>
        ))}
    </ul>
  );
}

/** Teacher: own month. */
export function MyAttendancePage() {
  const { t } = useTranslation();
  const [month, setMonth] = useState(currentMonthIST());
  const data = useQuery({
    queryKey: ['teacher-month', 'me', month],
    queryFn: ({ signal }) => api.get<TeacherMonth[]>('/attendance/teachers', { month }, signal),
  });
  const mine = data.data?.[0];
  return (
    <section className="space-y-4">
      <PageHeader title={t('attendance.mine')} />
      <MonthPicker month={month} onChange={setMonth} />
      {data.isPending && <Skeleton />}
      {mine && (
        <>
          <SummaryCards summary={mine.summary} />
          <Card>
            <DayList month={mine} />
          </Card>
        </>
      )}
    </section>
  );
}

/** HM: every teacher's month, edit any day (source HEADMASTER, audited). */
export function TeacherAttendancePage() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [month, setMonth] = useState(currentMonthIST());
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ teacher: TeacherMonth; date: string } | null>(null);
  const [status, setStatus] = useState<AttendanceStatus>('PRESENT');
  const [note, setNote] = useState('');
  const data = useQuery({
    queryKey: ['teacher-month', 'all', month],
    queryFn: ({ signal }) => api.get<TeacherMonth[]>('/attendance/teachers', { month }, signal),
  });
  const save = useMutation({
    mutationFn: () =>
      api.put(`/attendance/teachers/${editing?.teacher.teacher_id ?? ''}/${editing?.date ?? ''}`, {
        status,
        note: note.trim() || null,
      }),
    onSuccess: async () => {
      setEditing(null);
      toast.show(t('common.saved'));
      await queryClient.invalidateQueries({ queryKey: ['teacher-month'] });
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });

  return (
    <section className="space-y-4">
      <PageHeader title={t('attendance.teachers')} />
      <MonthPicker month={month} onChange={setMonth} />
      {data.isPending && <Skeleton />}
      {data.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void data.refetch()} />
      )}
      <ul className="space-y-2">
        {data.data?.map((m) => (
          <Card as="li" key={m.teacher_id}>
            <button
              type="button"
              className="flex w-full items-center justify-between text-left"
              onClick={() => setOpen(open === m.teacher_id ? null : m.teacher_id)}
            >
              <span className="font-semibold">{m.teacher_name}</span>
              <span className="text-sm text-slate-600">
                {t('attendance.teacherSummary', {
                  present: m.summary.present,
                  total: m.summary.working_days,
                  unmarked: m.summary.not_marked,
                })}
              </span>
            </button>
            {open === m.teacher_id && (
              <div className="mt-2">
                <DayList
                  month={m}
                  onEdit={(date) => {
                    const day = m.days.find((d) => d.date === date);
                    setStatus(day?.status ?? 'PRESENT');
                    setNote(day?.note ?? '');
                    setEditing({ teacher: m, date });
                  }}
                />
              </div>
            )}
          </Card>
        ))}
      </ul>
      <Dialog
        open={editing !== null}
        onOpenChange={(o) => !o && setEditing(null)}
        title={editing ? `${editing.teacher.teacher_name} · ${formatDate(editing.date)}` : ''}
      >
        <div className="space-y-3">
          <Field label={t('attendance.statusLabel')}>
            {(id) => (
              <Select
                id={id}
                value={status}
                onChange={(e) => setStatus(e.target.value as AttendanceStatus)}
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {t(`attendance.status.${s}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t('attendance.note')}>
            {(id) => <Input id={id} value={note} onChange={(e) => setNote(e.target.value)} />}
          </Field>
          <Button block busy={save.isPending} onClick={() => save.mutate()}>
            {t('common.save')}
          </Button>
        </div>
      </Dialog>
    </section>
  );
}
