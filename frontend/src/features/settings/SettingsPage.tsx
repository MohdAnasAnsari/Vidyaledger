import * as Switch from '@radix-ui/react-switch';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { ConfirmDialog, Dialog } from '../../components/Dialog';
import { Icon } from '../../components/icons';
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
import { formatDate } from '../../lib/format';
import { useAuth, useMe } from '../auth/useAuth';
import { IntakeConfigCard } from './IntakeConfigCard';
import { prepareLogo, useSchoolLogo } from './logo';

const WEEKDAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;
const FLAG_KEYS = [
  'attendance_students',
  'attendance_teachers',
  'notices',
  'payroll',
  'upi_pay_link',
  'google_form_intake',
] as const;

interface Settings {
  school_id: string;
  code: string;
  name: string;
  address: string;
  phone: string;
  logo_path: string | null;
  upi_vpa: string | null;
  receipt_prefix: string;
  session_start_month: number;
  weekly_off_days: string[];
  teacher_attendance_edit_days: number;
  student_attendance_edit_days: number;
  max_upload_mb: number;
}

interface AcademicSession {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  is_current: boolean;
}

function useErrorToast() {
  const toast = useToast();
  const { t } = useTranslation();
  return (e: unknown) =>
    toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
}

interface SchoolFormValues {
  name: string;
  address: string;
  phone: string;
  receipt_prefix: string;
  upi_vpa: string;
  session_start_month: string;
  weekly_off_days: string[];
  student_attendance_edit_days: string;
  teacher_attendance_edit_days: string;
  max_upload_mb: string;
}

function SchoolForm({ settings }: { settings: Settings }) {
  const { t } = useTranslation();
  const toast = useToast();
  const onError = useErrorToast();
  const queryClient = useQueryClient();
  const { reloadMe } = useAuth();
  const form = useForm<SchoolFormValues>({
    defaultValues: {
      name: settings.name,
      address: settings.address,
      phone: settings.phone,
      receipt_prefix: settings.receipt_prefix,
      upi_vpa: settings.upi_vpa ?? '',
      session_start_month: String(settings.session_start_month),
      weekly_off_days: settings.weekly_off_days,
      student_attendance_edit_days: String(settings.student_attendance_edit_days),
      teacher_attendance_edit_days: String(settings.teacher_attendance_edit_days),
      max_upload_mb: String(settings.max_upload_mb),
    },
  });
  const save = useMutation({
    mutationFn: (v: SchoolFormValues) =>
      api.patch<Settings>('/settings', {
        name: v.name,
        address: v.address,
        phone: v.phone,
        receipt_prefix: v.receipt_prefix.toUpperCase(),
        upi_vpa: v.upi_vpa.trim() || null,
        session_start_month: Number(v.session_start_month),
        weekly_off_days: v.weekly_off_days,
        student_attendance_edit_days: Number(v.student_attendance_edit_days),
        teacher_attendance_edit_days: Number(v.teacher_attendance_edit_days),
        max_upload_mb: Number(v.max_upload_mb),
      }),
    onSuccess: async () => {
      toast.show(t('common.saved'));
      await queryClient.invalidateQueries({ queryKey: ['settings'] });
      await reloadMe();
    },
    onError,
  });

  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((v) => save.mutate(v))}>
      <Card className="space-y-4">
        <h2 className="font-semibold">{t('settings.school')}</h2>
        <Field label={t('settings.name')}>
          {(id) => <Input id={id} {...form.register('name', { required: true })} />}
        </Field>
        <Field label={t('settings.address')}>
          {(id) => <Input id={id} {...form.register('address')} />}
        </Field>
        <Field label={t('settings.phone')}>
          {(id) => <Input id={id} type="tel" {...form.register('phone')} />}
        </Field>
        <Field label={t('settings.receiptPrefix')} hint={t('settings.receiptPrefixHint')}>
          {(id, d) => <Input id={id} aria-describedby={d} {...form.register('receipt_prefix')} />}
        </Field>
        <Field label={t('settings.upiVpa')} hint={t('settings.upiVpaHint')}>
          {(id, d) => (
            <Input
              id={id}
              aria-describedby={d}
              placeholder="school@upi"
              {...form.register('upi_vpa')}
            />
          )}
        </Field>
      </Card>

      <Card className="space-y-4">
        <h2 className="font-semibold">{t('settings.rules')}</h2>
        <Field label={t('settings.sessionStartMonth')}>
          {(id) => (
            <Select id={id} {...form.register('session_start_month')}>
              {Array.from({ length: 12 }, (_, i) => (
                <option key={i + 1} value={i + 1}>
                  {new Date(2000, i, 1).toLocaleString('en-GB', { month: 'long' })}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <fieldset>
          <legend className="mb-2 text-sm font-medium">{t('settings.weeklyOff')}</legend>
          <div className="flex flex-wrap gap-2">
            {WEEKDAYS.map((day) => (
              <label
                key={day}
                className="flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-3"
              >
                <input type="checkbox" value={day} {...form.register('weekly_off_days')} />
                {t(`weekdays.${day}`)}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label={t('settings.studentEditDays')} hint={t('settings.studentEditDaysHint')}>
          {(id, d) => (
            <Input
              id={id}
              aria-describedby={d}
              type="number"
              min={0}
              max={31}
              {...form.register('student_attendance_edit_days')}
            />
          )}
        </Field>
        <Field label={t('settings.teacherEditDays')} hint={t('settings.teacherEditDaysHint')}>
          {(id, d) => (
            <Input
              id={id}
              aria-describedby={d}
              type="number"
              min={0}
              max={31}
              {...form.register('teacher_attendance_edit_days')}
            />
          )}
        </Field>
        <Field label={t('settings.maxUpload')}>
          {(id) => (
            <Input id={id} type="number" min={1} max={10} {...form.register('max_upload_mb')} />
          )}
        </Field>
      </Card>
      <Button type="submit" block busy={save.isPending}>
        {t('common.save')}
      </Button>
    </form>
  );
}

/** Logo shown in the app header for everyone in the school and printed on invoices. */
function LogoCard() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { reloadMe } = useAuth();
  const logo = useSchoolLogo();
  const me = useMe();
  const hasLogo = Boolean(me.school_logo);
  const fileInput = useRef<HTMLInputElement>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const showError = (e: unknown) =>
    toast.show(
      e instanceof ApiError || e instanceof Error ? e.message : t('common.unexpectedError'),
      'error',
    );
  const refresh = async () => {
    await reloadMe();
    await queryClient.invalidateQueries({ queryKey: ['settings'] });
  };

  const upload = useMutation({
    mutationFn: async (file: File) => {
      let image: Blob;
      try {
        image = await prepareLogo(file);
      } catch {
        throw new Error(t('settings.logoNotImage'));
      }
      const body = new FormData();
      body.append('file', image, image.type === 'image/png' ? 'logo.png' : 'logo.jpg');
      return api.post('/settings/logo', body);
    },
    onSuccess: async () => {
      toast.show(t('settings.logoSaved'));
      await refresh();
    },
    onError: showError,
  });
  const remove = useMutation({
    mutationFn: () => api.del('/settings/logo'),
    onSuccess: async () => {
      setConfirmRemove(false);
      toast.show(t('settings.logoRemoved'));
      await refresh();
    },
    onError: showError,
  });

  return (
    <div id="logo" className="scroll-mt-24">
      <Card className="space-y-3">
        <h2 className="font-semibold">{t('settings.logo')}</h2>
        <div className="flex items-center gap-4">
          <div className="flex h-20 w-20 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-slate-200 bg-white">
            {logo ? (
              <img
                src={logo}
                alt={t('settings.logoAlt')}
                className="h-full w-full object-contain"
              />
            ) : (
              <Icon name="image" className="h-8 w-8 text-slate-400" />
            )}
          </div>
          <p className="text-sm text-slate-600">{t('settings.logoHelp')}</p>
        </div>
        <input
          ref={fileInput}
          type="file"
          accept="image/png,image/jpeg,image/webp,image/*"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = ''; // picking the same file again still triggers a change
            if (file) upload.mutate(file);
          }}
        />
        <div className="flex flex-wrap gap-2">
          <Button busy={upload.isPending} onClick={() => fileInput.current?.click()}>
            {hasLogo ? t('settings.logoChange') : t('settings.logoUpload')}
          </Button>
          {hasLogo && (
            <Button variant="ghost" className="text-red-700" onClick={() => setConfirmRemove(true)}>
              {t('settings.logoRemove')}
            </Button>
          )}
        </div>
      </Card>
      <ConfirmDialog
        open={confirmRemove}
        onOpenChange={setConfirmRemove}
        title={t('settings.logoRemove')}
        confirmLabel={t('settings.logoRemove')}
        danger
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
      >
        {t('settings.logoRemoveConfirm')}
      </ConfirmDialog>
    </div>
  );
}

function FlagsCard() {
  const { t } = useTranslation();
  const onError = useErrorToast();
  const queryClient = useQueryClient();
  const { reloadMe } = useAuth();
  const flags = useQuery({
    queryKey: ['feature-flags'],
    queryFn: ({ signal }) => api.get<Record<string, boolean>>('/feature-flags', undefined, signal),
  });
  const toggle = useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) =>
      api.patch<Record<string, boolean>>('/feature-flags', { flags: { [key]: enabled } }),
    onSuccess: async (data) => {
      queryClient.setQueryData(['feature-flags'], data);
      await reloadMe();
    },
    onError,
  });

  return (
    <Card className="space-y-3">
      <h2 className="font-semibold">{t('settings.features')}</h2>
      {flags.isPending && <Skeleton lines={2} />}
      {FLAG_KEYS.map((key) =>
        flags.data ? (
          <div key={key} className="flex min-h-11 items-center justify-between gap-3">
            <label htmlFor={`flag-${key}`} className="text-slate-800">
              {t(`flags.${key}`)}
            </label>
            <Switch.Root
              id={`flag-${key}`}
              checked={flags.data[key] ?? false}
              disabled={toggle.isPending}
              onCheckedChange={(enabled) => toggle.mutate({ key, enabled })}
              className="relative h-7 w-12 shrink-0 rounded-full bg-slate-300 data-[state=checked]:bg-indigo-700"
            >
              <Switch.Thumb className="block h-6 w-6 translate-x-0.5 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-[22px]" />
            </Switch.Root>
          </div>
        ) : null,
      )}
    </Card>
  );
}

function SessionsCard() {
  const { t } = useTranslation();
  const toast = useToast();
  const onError = useErrorToast();
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const sessions = useQuery({
    queryKey: ['sessions'],
    queryFn: ({ signal }) => api.get<AcademicSession[]>('/sessions', undefined, signal),
  });
  const makeCurrent = useMutation({
    mutationFn: (id: string) => api.post(`/sessions/${id}/make-current`),
    onSuccess: async () => {
      toast.show(t('common.saved'));
      await queryClient.invalidateQueries({ queryKey: ['sessions'] });
    },
    onError,
  });
  const form = useForm({ defaultValues: { name: '', start_date: '', end_date: '' } });
  const create = useMutation({
    mutationFn: (v: { name: string; start_date: string; end_date: string }) =>
      api.post('/sessions', v),
    onSuccess: async () => {
      setAdding(false);
      form.reset();
      await queryClient.invalidateQueries({ queryKey: ['sessions'] });
    },
    onError,
  });

  return (
    <Card className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{t('settings.sessions')}</h2>
        <Button variant="secondary" onClick={() => setAdding(true)}>
          {t('common.add')}
        </Button>
      </div>
      <ul className="divide-y divide-slate-200">
        {sessions.data?.map((s) => (
          <li
            key={s.id}
            className="flex min-h-12 flex-wrap items-center justify-between gap-2 py-2"
          >
            <div>
              <p className="font-medium">{s.name}</p>
              <p className="text-sm text-slate-600">
                {formatDate(s.start_date)} – {formatDate(s.end_date)}
              </p>
            </div>
            {s.is_current ? (
              <Badge tone="green">{t('settings.current')}</Badge>
            ) : (
              <Button
                variant="ghost"
                busy={makeCurrent.isPending}
                onClick={() => makeCurrent.mutate(s.id)}
              >
                {t('settings.makeCurrent')}
              </Button>
            )}
          </li>
        ))}
      </ul>
      <Dialog open={adding} onOpenChange={setAdding} title={t('settings.addSession')}>
        <form className="space-y-4" onSubmit={form.handleSubmit((v) => create.mutate(v))}>
          <Field label={t('settings.sessionName')} hint="2027-28">
            {(id, d) => (
              <Input id={id} aria-describedby={d} {...form.register('name', { required: true })} />
            )}
          </Field>
          <Field label={t('settings.startDate')}>
            {(id) => (
              <Input id={id} type="date" {...form.register('start_date', { required: true })} />
            )}
          </Field>
          <Field label={t('settings.endDate')}>
            {(id) => (
              <Input id={id} type="date" {...form.register('end_date', { required: true })} />
            )}
          </Field>
          <Button type="submit" block busy={create.isPending}>
            {t('common.save')}
          </Button>
        </form>
      </Dialog>
    </Card>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: ({ signal }) => api.get<Settings>('/settings', undefined, signal),
  });

  return (
    <section className="space-y-4">
      <PageHeader title={t('more.settings')} />
      <LogoCard />
      {settings.isPending && <Skeleton lines={4} />}
      {settings.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void settings.refetch()} />
      )}
      {settings.data && <SchoolForm key={settings.dataUpdatedAt} settings={settings.data} />}
      <FlagsCard />
      <IntakeConfigCard />
      <SessionsCard />
    </section>
  );
}
