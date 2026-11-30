import * as Tabs from '@radix-ui/react-tabs';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { useParams, useSearchParams } from 'react-router';
import { ConfirmDialog, Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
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
import { downloadFile } from '../../lib/download';
import { formatDate, todayIST } from '../../lib/format';
import { useClasses } from '../academics/api';
import { AttendanceMonth } from '../attendance/StudentAttendancePage';
import { useFeature, useMe } from '../auth/useAuth';
import { FeesBody } from '../fees/StudentFeesPage';
import { useStudent, type Student, type StudentCreated } from './api';
import { cleanPhone } from './form';
import { PinDialog } from './PinDialog';
import { StatusBadge } from './StudentsPage';

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2">
      <dt className="text-slate-600">{label}</dt>
      <dd className="text-right font-medium text-slate-900">{children}</dd>
    </div>
  );
}

function useErrorToast() {
  const toast = useToast();
  const { t } = useTranslation();
  return (e: unknown) =>
    toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
}

interface EditValues {
  full_name: string;
  father_name: string;
  father_phone: string;
  student_phone: string;
  class_id: string;
  roll_no: string;
  join_date: string;
  address: string;
}

function EditDialog({ student, onClose }: { student: Student; onClose: () => void }) {
  const { t } = useTranslation();
  const me = useMe();
  const classes = useClasses();
  const queryClient = useQueryClient();
  const onError = useErrorToast();
  const [pin, setPin] = useState<StudentCreated | null>(null);
  const isHM = me.role === 'HEADMASTER';
  const full = isHM || (student.status === 'PENDING' && student.created_by === me.id);
  const form = useForm<EditValues>({
    defaultValues: {
      full_name: student.full_name,
      father_name: student.father_name,
      father_phone: student.father_phone,
      student_phone: student.student_phone ?? '',
      class_id: student.class_id,
      roll_no: student.roll_no === null ? '' : String(student.roll_no),
      join_date: student.join_date,
      address: student.address ?? '',
    },
  });
  const save = useMutation({
    mutationFn: (v: EditValues) => {
      const body: Record<string, unknown> = {
        full_name: v.full_name,
        father_name: v.father_name,
        father_phone: cleanPhone(v.father_phone),
        student_phone: v.student_phone.trim() ? cleanPhone(v.student_phone) : null,
      };
      if (full) {
        if (v.class_id !== student.class_id) body.class_id = v.class_id;
        if (v.roll_no.trim()) body.roll_no = Number(v.roll_no);
        body.join_date = v.join_date;
        body.address = v.address.trim() || null;
      }
      return api.patch<StudentCreated>(`/students/${student.id}`, body);
    },
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ['student', student.id] });
      await queryClient.invalidateQueries({ queryKey: ['students'] });
      if (result.one_time_pin) setPin(result);
      else onClose();
    },
    onError,
  });

  if (pin) {
    return <PinDialog pin={pin.one_time_pin} phone={pin.login_phone} onClose={onClose} />;
  }
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t('students.edit')}>
      <form className="space-y-3" onSubmit={form.handleSubmit((v) => save.mutate(v))}>
        <Field label={t('students.fullName')}>
          {(id) => <Input id={id} {...form.register('full_name')} />}
        </Field>
        <Field label={t('students.fatherName')}>
          {(id) => <Input id={id} {...form.register('father_name')} />}
        </Field>
        <Field label={t('students.fatherPhone')}>
          {(id) => <Input id={id} type="tel" {...form.register('father_phone')} />}
        </Field>
        <Field label={t('students.studentPhone')}>
          {(id) => <Input id={id} type="tel" {...form.register('student_phone')} />}
        </Field>
        {full && (
          <>
            <Field label={t('students.class')} hint={t('students.classChangeHint')}>
              {(id, d) => (
                <Select id={id} aria-describedby={d} {...form.register('class_id')}>
                  {classes.data?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t('students.rollNo')}>
              {(id) => <Input id={id} inputMode="numeric" {...form.register('roll_no')} />}
            </Field>
            <Field label={t('students.joinDate')}>
              {(id) => <Input id={id} type="date" {...form.register('join_date')} />}
            </Field>
            <Field label={t('students.address')}>
              {(id) => <Input id={id} {...form.register('address')} />}
            </Field>
          </>
        )}
        <Button type="submit" block busy={save.isPending}>
          {t('common.save')}
        </Button>
      </form>
    </Dialog>
  );
}

function SubjectsDialog({ student, onClose }: { student: Student; onClose: () => void }) {
  const { t } = useTranslation();
  const classes = useClasses();
  const queryClient = useQueryClient();
  const toast = useToast();
  const onError = useErrorToast();
  const offered = classes.data?.find((c) => c.id === student.class_id)?.subjects ?? [];
  const [selected, setSelected] = useState(() => new Set(student.subjects.map((s) => s.id)));
  const save = useMutation({
    mutationFn: () => api.post(`/students/${student.id}/subjects`, { subject_ids: [...selected] }),
    onSuccess: async () => {
      toast.show(t('students.subjectsChanged'));
      await queryClient.invalidateQueries({ queryKey: ['student', student.id] });
      onClose();
    },
    onError,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('students.changeSubjects')}
      description={t('students.subjectsNextMonth')}
    >
      <div className="space-y-2">
        {offered.map((s) => (
          <label key={s.id} className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              className="h-5 w-5"
              checked={selected.has(s.id)}
              onChange={(e) => {
                const next = new Set(selected);
                if (e.target.checked) next.add(s.id);
                else next.delete(s.id);
                setSelected(next);
              }}
            />
            {s.name}
          </label>
        ))}
        <Button block busy={save.isPending} onClick={() => save.mutate()}>
          {t('common.save')}
        </Button>
      </div>
    </Dialog>
  );
}

function LeaveDialog({ student, onClose }: { student: Student; onClose: () => void }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const onError = useErrorToast();
  const [date, setDate] = useState(todayIST());
  const save = useMutation({
    mutationFn: () => api.post(`/students/${student.id}/leave`, { leave_date: date }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['student', student.id] });
      await queryClient.invalidateQueries({ queryKey: ['students'] });
      onClose();
    },
    onError,
  });
  return (
    <ConfirmDialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('students.markLeft')}
      confirmLabel={t('students.markLeft')}
      danger
      busy={save.isPending}
      onConfirm={() => save.mutate()}
    >
      <p className="mb-3">{t('students.leaveConfirm', { name: student.full_name })}</p>
      <Field label={t('students.leaveDate')}>
        {(id) => (
          <Input id={id} type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        )}
      </Field>
    </ConfirmDialog>
  );
}

type Open = 'edit' | 'subjects' | 'leave' | 'reset' | 'anonymize' | null;
type StudentTab = 'profile' | 'fees' | 'attendance';

export function StudentDetailPage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const attendanceOn = useFeature('attendance_students');
  const me = useMe();
  const student = useStudent(id);
  const queryClient = useQueryClient();
  const onError = useErrorToast();
  const [open, setOpen] = useState<Open>(null);
  const [pin, setPin] = useState<{ pin: string; phone: string } | null>(null);
  const isHM = me.role === 'HEADMASTER';

  const resetPin = useMutation({
    mutationFn: () =>
      api.post<{ login_phone: string; one_time_pin: string }>(`/students/${id ?? ''}/reset-pin`),
    onSuccess: (r) => {
      setOpen(null);
      setPin({ pin: r.one_time_pin, phone: r.login_phone });
    },
    onError,
  });
  const anonymize = useMutation({
    mutationFn: () => api.post(`/students/${id ?? ''}/anonymize`, { confirm: true }),
    onSuccess: async () => {
      setOpen(null);
      await queryClient.invalidateQueries({ queryKey: ['student', id] });
    },
    onError,
  });
  const [exporting, setExporting] = useState(false);
  const exportData = async () => {
    setExporting(true);
    try {
      await downloadFile(`/students/${id ?? ''}/export`, `student-${(id ?? '').slice(0, 8)}.json`);
    } catch (e) {
      onError(e);
    } finally {
      setExporting(false);
    }
  };
  const activate = useMutation({
    mutationFn: () => api.post<StudentCreated>(`/students/${id ?? ''}/activate`),
    onSuccess: async (r) => {
      await queryClient.invalidateQueries({ queryKey: ['student', id] });
      if (r.one_time_pin) setPin({ pin: r.one_time_pin, phone: r.login_phone ?? '' });
    },
    onError,
  });

  if (student.isPending) return <Skeleton lines={4} />;
  if (student.isError)
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void student.refetch()} />;
  const s = student.data;
  const tabs: StudentTab[] = attendanceOn ? ['profile', 'fees', 'attendance'] : ['profile', 'fees'];
  const requested = params.get('tab') as StudentTab | null;
  const tab: StudentTab = requested && tabs.includes(requested) ? requested : 'profile';

  return (
    <section className="space-y-4">
      <div>
        <PageHeader title={s.full_name} action={<StatusBadge status={s.status} />} />
        <p className="-mt-3 text-sm text-slate-600">
          {t('students.class')} {s.class_label}
          {s.roll_no !== null && ` · ${t('students.rollShort')} ${String(s.roll_no)}`}
          {` · ${t('students.fatherShort')} ${s.father_name}`}
        </p>
      </div>
      <Tabs.Root
        value={tab}
        onValueChange={(value) => {
          const next = new URLSearchParams(params);
          if (value === 'profile') next.delete('tab');
          else next.set('tab', value);
          setParams(next, { replace: true });
        }}
      >
        <Tabs.List
          aria-label={t('students.sections')}
          className={`mb-4 grid rounded-xl bg-slate-200 p-1 ${
            tabs.length === 3 ? 'grid-cols-3' : 'grid-cols-2'
          }`}
        >
          {tabs.map((v) => (
            <Tabs.Trigger
              key={v}
              value={v}
              className="min-h-11 rounded-lg text-sm font-semibold text-slate-700 data-[state=active]:bg-white data-[state=active]:text-indigo-800 data-[state=active]:shadow"
            >
              {t(`students.tab.${v}`)}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="fees">
          <FeesBody studentId={s.id} studentName={s.full_name} />
        </Tabs.Content>
        {attendanceOn && (
          <Tabs.Content value="attendance">
            <AttendanceMonth studentId={s.id} initialMonth={params.get('month')} />
          </Tabs.Content>
        )}
        <Tabs.Content value="profile" className="space-y-4">
          <Card>
            <dl className="divide-y divide-slate-100">
              <Row label={t('students.class')}>
                {s.class_label}
                {s.roll_no !== null && ` · #${String(s.roll_no)}`}
              </Row>
              <Row label={t('students.fatherName')}>{s.father_name}</Row>
              <Row label={t('students.fatherPhone')}>{s.father_phone}</Row>
              {s.student_phone && <Row label={t('students.studentPhone')}>{s.student_phone}</Row>}
              <Row label={t('students.joinDate')}>{formatDate(s.join_date)}</Row>
              {s.leave_date && (
                <Row label={t('students.leaveDate')}>{formatDate(s.leave_date)}</Row>
              )}
              {s.dob && <Row label={t('students.dob')}>{formatDate(s.dob)}</Row>}
              <Row label={t('students.subjects')}>
                {s.subjects.length ? s.subjects.map((x) => x.name).join(', ') : '—'}
              </Row>
              <Row label={t('students.addedBy')}>
                {s.created_by_name ?? '—'}
                {s.source === 'GOOGLE_FORM' ? ` · ${t('students.viaForm')}` : ''}
              </Row>
            </dl>
          </Card>
          <div className="flex flex-wrap gap-2">
            {s.status !== 'LEFT' && (
              <Button variant="secondary" onClick={() => setOpen('edit')}>
                {t('common.edit')}
              </Button>
            )}
            {s.status === 'PENDING' && (
              <Button busy={activate.isPending} onClick={() => activate.mutate()}>
                {t('students.activate')}
              </Button>
            )}
            {s.status === 'ACTIVE' && (
              <Button variant="secondary" onClick={() => setOpen('reset')}>
                {t('students.resetPin')}
              </Button>
            )}
            {isHM && s.status === 'ACTIVE' && (
              <>
                <Button variant="secondary" onClick={() => setOpen('subjects')}>
                  {t('students.changeSubjects')}
                </Button>
                <Button variant="danger" onClick={() => setOpen('leave')}>
                  {t('students.markLeft')}
                </Button>
              </>
            )}
            {isHM && (
              <Button variant="secondary" busy={exporting} onClick={() => void exportData()}>
                {t('privacy.export')}
              </Button>
            )}
            {isHM && s.status === 'LEFT' && !s.full_name.startsWith('Former student #') && (
              <Button variant="danger" onClick={() => setOpen('anonymize')}>
                {t('privacy.anonymize')}
              </Button>
            )}
          </div>
        </Tabs.Content>
      </Tabs.Root>

      {open === 'edit' && <EditDialog student={s} onClose={() => setOpen(null)} />}
      {open === 'subjects' && <SubjectsDialog student={s} onClose={() => setOpen(null)} />}
      {open === 'leave' && <LeaveDialog student={s} onClose={() => setOpen(null)} />}
      <ConfirmDialog
        open={open === 'reset'}
        onOpenChange={(o) => !o && setOpen(null)}
        title={t('students.resetPin')}
        confirmLabel={t('common.confirm')}
        busy={resetPin.isPending}
        onConfirm={() => resetPin.mutate()}
      >
        {t('students.resetPinConfirm', { phone: s.father_phone })}
      </ConfirmDialog>
      <ConfirmDialog
        open={open === 'anonymize'}
        danger
        onOpenChange={(o) => !o && setOpen(null)}
        title={t('privacy.anonymizeTitle', { name: s.full_name })}
        confirmLabel={t('privacy.anonymize')}
        busy={anonymize.isPending}
        onConfirm={() => anonymize.mutate()}
      >
        {t('privacy.anonymizeText')}
      </ConfirmDialog>
      <PinDialog pin={pin?.pin ?? null} phone={pin?.phone ?? null} onClose={() => setPin(null)} />
    </section>
  );
}
