import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ConfirmDialog, Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Textarea,
} from '../../components/ui';
import { ApiError, api, type Page } from '../../lib/api';
import {
  currentMonthIST,
  formatDate,
  formatINR,
  formatMonth,
  parseRupeesToPaise,
  todayIST,
} from '../../lib/format';
import { useMe } from '../auth/useAuth';
import type { Teacher } from '../teachers/TeachersPage';

type Mode = 'CASH' | 'UPI' | 'OTHER';

interface TeacherPayment {
  id: string;
  teacher_id: string;
  teacher_name: string | null;
  for_month: string;
  amount_paise: number;
  paid_on: string;
  mode: Mode | 'ONLINE';
  note: string | null;
  status: 'ACTIVE' | 'VOID';
  void_reason: string | null;
  voided_at: string | null;
  recorded_by_name: string | null;
  created_at: string;
}

interface PaymentList {
  items: TeacherPayment[];
  page: number;
  limit: number;
  total: number;
  months: { month: string; total_paise: number; count: number }[];
  total_paise: number;
}

const PAGE = 30;

function useActiveTeachers() {
  return useQuery({
    queryKey: ['teachers', 'active-all'],
    queryFn: ({ signal }) => api.get<Page<Teacher>>('/teachers', { page: 1, limit: 100 }, signal),
    select: (page) => page.items.filter((t) => t.is_active),
  });
}

function RecordDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const teachers = useActiveTeachers();
  const [teacherId, setTeacherId] = useState('');
  const [forMonth, setForMonth] = useState(currentMonthIST());
  const [amount, setAmount] = useState('');
  const [paidOn, setPaidOn] = useState(todayIST());
  const [mode, setMode] = useState<Mode>('CASH');
  const [note, setNote] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const paise = parseRupeesToPaise(amount);
  const teacher = teachers.data?.find((x) => x.id === teacherId);

  const save = useMutation({
    mutationFn: () =>
      api.post<TeacherPayment>('/teacher-payments', {
        teacher_id: teacherId,
        for_month: forMonth,
        amount_paise: paise,
        paid_on: paidOn,
        mode,
        note: note.trim() || null,
      }),
    onSuccess: async () => {
      toast.show(t('payroll.saved'));
      await queryClient.invalidateQueries({ queryKey: ['teacher-payments'] });
      onClose();
    },
    onError: (e) => {
      setConfirming(false);
      setError(e instanceof ApiError ? e.message : t('common.unexpectedError'));
    },
  });

  if (confirming && teacher && paise) {
    return (
      <ConfirmDialog
        open
        onOpenChange={(o) => !o && setConfirming(false)}
        title={t('payroll.confirmTitle')}
        confirmLabel={t('payroll.record')}
        busy={save.isPending}
        onConfirm={() => save.mutate()}
      >
        <p className="text-lg">
          {t('payroll.confirmText', {
            amount: formatINR(paise),
            name: teacher.full_name,
            month: formatMonth(forMonth),
          })}
        </p>
      </ConfirmDialog>
    );
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t('payroll.record')}>
      <form
        noValidate
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          if (!teacher) return setError(t('payroll.pickTeacher'));
          if (paise === null || paise <= 0) return setError(t('fees.amountInvalid'));
          setConfirming(true);
        }}
      >
        <Field label={t('payroll.teacher')}>
          {(id) => (
            <Select id={id} value={teacherId} onChange={(e) => setTeacherId(e.target.value)}>
              <option value="">{t('payroll.pickTeacher')}</option>
              {teachers.data?.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.full_name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t('payroll.forMonth')}>
            {(id) => (
              <Input
                id={id}
                type="month"
                value={forMonth}
                onChange={(e) => setForMonth(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('payroll.amount')}>
            {(id) => (
              <Input
                id={id}
                inputMode="decimal"
                placeholder="0.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('fees.paidOn')}>
            {(id) => (
              <Input
                id={id}
                type="date"
                max={todayIST()}
                value={paidOn}
                onChange={(e) => setPaidOn(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('fees.modeLabel')}>
            {(id) => (
              <Select id={id} value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
                {(['CASH', 'UPI', 'OTHER'] as const).map((m) => (
                  <option key={m} value={m}>
                    {t(`fees.mode.${m}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label={t('payroll.note')}>
          {(id) => (
            <Textarea id={id} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          )}
        </Field>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <Button type="submit" block>
          {t('common.next')}
        </Button>
      </form>
    </Dialog>
  );
}

function VoidDialog({ payment, onClose }: { payment: TeacherPayment; onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [reason, setReason] = useState('');
  const voidIt = useMutation({
    mutationFn: () => api.post(`/teacher-payments/${payment.id}/void`, { reason: reason.trim() }),
    onSuccess: async () => {
      toast.show(t('payroll.voided'));
      await queryClient.invalidateQueries({ queryKey: ['teacher-payments'] });
      onClose();
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });
  return (
    <ConfirmDialog
      open
      danger
      onOpenChange={(o) => !o && onClose()}
      title={t('payroll.voidTitle')}
      confirmLabel={t('fees.voidPayment')}
      busy={voidIt.isPending}
      onConfirm={() => {
        if (reason.trim().length >= 3) voidIt.mutate();
      }}
    >
      <p>
        {t('payroll.voidText', {
          amount: formatINR(payment.amount_paise),
          name: payment.teacher_name ?? '',
          month: formatMonth(payment.for_month),
        })}
      </p>
      <Field label={t('fees.voidReason')}>
        {(id) => <Input id={id} value={reason} onChange={(e) => setReason(e.target.value)} />}
      </Field>
    </ConfirmDialog>
  );
}

function PaymentsList({ teacherId, canEdit }: { teacherId?: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [voiding, setVoiding] = useState<TeacherPayment | null>(null);
  const list = useQuery({
    queryKey: ['teacher-payments', teacherId ?? 'all', page],
    queryFn: ({ signal }) =>
      api.get<PaymentList>(
        '/teacher-payments',
        { teacher_id: teacherId || undefined, page, limit: PAGE },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
  if (list.isPending) return <Skeleton lines={4} />;
  if (list.isError)
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void list.refetch()} />;
  const data = list.data;
  const pages = Math.max(1, Math.ceil(data.total / data.limit));
  return (
    <div className="space-y-3">
      {data.months.length > 0 && (
        <Card>
          <h2 className="mb-2 font-semibold">{t('payroll.monthTotals')}</h2>
          <ul className="divide-y divide-slate-100">
            {data.months.slice(0, 12).map((m) => (
              <li key={m.month} className="flex min-h-10 items-center justify-between">
                <span>{formatMonth(m.month)}</span>
                <span className="font-semibold">{formatINR(m.total_paise)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {data.items.length === 0 ? (
        <EmptyState title={t('payroll.empty')} />
      ) : (
        <ul className="space-y-2">
          {data.items.map((p) => (
            <Card as="li" key={p.id} className={p.status === 'VOID' ? 'opacity-70' : ''}>
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-semibold">
                    {formatINR(p.amount_paise)}
                    {canEdit && p.teacher_name && (
                      <span className="font-normal"> · {p.teacher_name}</span>
                    )}
                  </p>
                  <p className="text-sm text-slate-600">
                    {t('payroll.line', {
                      month: formatMonth(p.for_month),
                      date: formatDate(p.paid_on),
                      mode: t(`fees.mode.${p.mode}`),
                    })}
                  </p>
                  {p.note && <p className="text-sm text-slate-700">{p.note}</p>}
                  {p.status === 'VOID' && (
                    <p className="text-sm text-red-700">
                      {t('payroll.voidedBecause', { reason: p.void_reason ?? '' })}
                    </p>
                  )}
                </div>
                {p.status === 'VOID' ? (
                  <Badge tone="red">{t('fees.void')}</Badge>
                ) : (
                  canEdit && (
                    <Button variant="ghost" className="text-red-700" onClick={() => setVoiding(p)}>
                      {t('fees.voidPayment')}
                    </Button>
                  )
                )}
              </div>
            </Card>
          ))}
        </ul>
      )}
      {pages > 1 && (
        <div className="flex items-center justify-between">
          <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            {t('common.previous')}
          </Button>
          <span className="text-sm text-slate-600">{t('common.pageOf', { page, pages })}</span>
          <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
            {t('common.next')}
          </Button>
        </div>
      )}
      {voiding && <VoidDialog payment={voiding} onClose={() => setVoiding(null)} />}
    </div>
  );
}

/** HM: record, void and review teacher payments (brief §8.10). */
export function TeacherPaymentsPage() {
  const { t } = useTranslation();
  const teachers = useActiveTeachers();
  const [teacherId, setTeacherId] = useState('');
  const [recording, setRecording] = useState(false);
  return (
    <section className="space-y-4">
      <PageHeader
        title={t('payroll.title')}
        action={<Button onClick={() => setRecording(true)}>{t('payroll.record')}</Button>}
      />
      <Field label={t('payroll.teacher')}>
        {(id) => (
          <Select id={id} value={teacherId} onChange={(e) => setTeacherId(e.target.value)}>
            <option value="">{t('payroll.allTeachers')}</option>
            {teachers.data?.map((x) => (
              <option key={x.id} value={x.id}>
                {x.full_name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <PaymentsList key={teacherId} teacherId={teacherId} canEdit />
      {recording && <RecordDialog onClose={() => setRecording(false)} />}
    </section>
  );
}

/** Teacher: own payment history and monthly totals; never anyone else's. */
export function MyPaymentsPage() {
  const { t } = useTranslation();
  const me = useMe();
  return (
    <section className="space-y-4">
      <PageHeader title={t('payroll.mine')} />
      <p className="text-sm text-slate-600">{me.full_name}</p>
      <PaymentsList canEdit={false} />
    </section>
  );
}
