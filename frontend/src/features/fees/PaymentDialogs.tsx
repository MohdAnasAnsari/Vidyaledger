import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ConfirmDialog, Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import { Button, Field, Input, Notice, Select, Textarea } from '../../components/ui';
import { ApiError, api, newIdempotencyKey } from '../../lib/api';
import { formatINR, formatMonth, parseRupeesToPaise, todayIST } from '../../lib/format';
import type { Due, Payment } from './api';
import { InvoiceActions } from './InvoiceActions';

function useInvalidateMoney(studentId: string) {
  const queryClient = useQueryClient();
  return async () => {
    await queryClient.invalidateQueries({ queryKey: ['ledger', studentId] });
    await queryClient.invalidateQueries({ queryKey: ['payments', studentId] });
  };
}

/** HM records a cash/UPI payment: form -> confirm (exact amount + student) -> invoice. */
export function RecordPaymentDialog({
  studentId,
  studentName,
  outstanding,
  onClose,
}: {
  studentId: string;
  studentName: string;
  outstanding: Due[];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const invalidate = useInvalidateMoney(studentId);
  // One key per dialog: a double tap or a retry after a timeout returns the same payment.
  const [key] = useState(newIdempotencyKey);
  const [amount, setAmount] = useState('');
  const [paidOn, setPaidOn] = useState(todayIST());
  const [mode, setMode] = useState('CASH');
  const [reference, setReference] = useState('');
  const [note, setNote] = useState('');
  const [months, setMonths] = useState<Set<string>>(new Set());
  const [step, setStep] = useState<'form' | 'confirm' | 'large' | 'done'>('form');
  const [pendingForLarge, setPendingForLarge] = useState(0);
  const [result, setResult] = useState<Payment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const paise = parseRupeesToPaise(amount);

  const submit = useMutation({
    mutationFn: (confirmLarge: boolean) =>
      api.post<Payment>(
        `/students/${studentId}/payments`,
        {
          amount_paise: paise,
          paid_on: paidOn,
          mode,
          reference: reference.trim() || null,
          note: note.trim() || null,
          months: months.size ? [...months].sort() : null,
          confirm_large_amount: confirmLarge,
        },
        { idempotencyKey: key },
      ),
    onSuccess: async (payment) => {
      setResult(payment);
      setStep('done');
      toast.show(t('fees.paymentRecorded'));
      await invalidate();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'CONFIRMATION_REQUIRED') {
        setPendingForLarge(Number(e.details.pending_paise ?? 0));
        setStep('large');
        return;
      }
      setStep('form');
      setError(e instanceof ApiError ? e.message : t('common.unexpectedError'));
    },
  });

  if (step === 'done' && result) {
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()} title={t('fees.paymentRecorded')}>
        <div className="space-y-3">
          <p>
            {t('fees.receivedFrom', { amount: formatINR(result.amount_paise), name: studentName })}
          </p>
          {result.invoice && (
            <>
              <p className="font-mono text-sm">{result.invoice.invoice_no}</p>
              <InvoiceActions invoice={result.invoice} />
            </>
          )}
          {result.unallocated_paise > 0 && (
            <Notice tone="indigo">
              {t('fees.keptAsCredit', { amount: formatINR(result.unallocated_paise) })}
            </Notice>
          )}
          <Button block onClick={onClose}>
            {t('common.done')}
          </Button>
        </div>
      </Dialog>
    );
  }

  if (step === 'confirm' || step === 'large') {
    return (
      <ConfirmDialog
        open
        onOpenChange={(o) => !o && setStep('form')}
        title={t('fees.confirmPayment')}
        confirmLabel={t('fees.recordPayment')}
        busy={submit.isPending}
        onConfirm={() => submit.mutate(step === 'large')}
      >
        <p className="text-lg">
          {t('fees.confirmText', { amount: formatINR(paise ?? 0), name: studentName })}
        </p>
        {step === 'large' && (
          <Notice>{t('fees.largeWarning', { pending: formatINR(pendingForLarge) })}</Notice>
        )}
      </ConfirmDialog>
    );
  }

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('fees.recordPayment')}
      description={studentName}
    >
      <form
        noValidate
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          if (paise === null || paise <= 0) {
            setError(t('fees.amountInvalid'));
            return;
          }
          setStep('confirm');
        }}
      >
        <Field label={t('fees.amount')}>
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
        <div className="grid grid-cols-2 gap-3">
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
              <Select id={id} value={mode} onChange={(e) => setMode(e.target.value)}>
                {(['CASH', 'UPI', 'OTHER'] as const).map((m) => (
                  <option key={m} value={m}>
                    {t(`fees.mode.${m}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        {mode !== 'CASH' && (
          <Field label={t('fees.reference')}>
            {(id) => (
              <Input id={id} value={reference} onChange={(e) => setReference(e.target.value)} />
            )}
          </Field>
        )}
        {outstanding.length > 0 && (
          <fieldset>
            <legend className="mb-1 text-sm font-medium">{t('fees.payMonths')}</legend>
            <p className="mb-2 text-xs text-slate-600">{t('fees.payMonthsHint')}</p>
            <div className="flex flex-wrap gap-2">
              {outstanding.map((d) => {
                const value = d.month.slice(0, 7);
                return (
                  <label
                    key={d.id}
                    className="flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-3 text-sm"
                  >
                    <input
                      type="checkbox"
                      checked={months.has(value)}
                      onChange={(e) => {
                        const next = new Set(months);
                        if (e.target.checked) next.add(value);
                        else next.delete(value);
                        setMonths(next);
                      }}
                    />
                    {formatMonth(d.month)} · {formatINR(d.outstanding_paise)}
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}
        <Field label={t('fees.note')}>
          {(id) => (
            <Textarea id={id} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          )}
        </Field>
        {error && (
          <p role="alert" className="text-red-700">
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

export function OverrideDialog({
  studentId,
  due,
  onClose,
}: {
  studentId: string;
  due: Due;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const invalidate = useInvalidateMoney(studentId);
  const [amount, setAmount] = useState(String(due.final_amount_paise / 100));
  const [reason, setReason] = useState(due.override_reason ?? '');
  const paise = parseRupeesToPaise(amount);
  const save = useMutation({
    mutationFn: () => api.patch(`/dues/${due.id}/override`, { final_amount_paise: paise, reason }),
    onSuccess: async () => {
      toast.show(t('common.saved'));
      await invalidate();
      onClose();
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('fees.adjustTitle', { month: formatMonth(due.month) })}
      description={t('fees.computedWas', { amount: formatINR(due.computed_amount_paise) })}
    >
      <div className="space-y-3">
        <Field label={t('fees.newAmount')}>
          {(id) => (
            <Input
              id={id}
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          )}
        </Field>
        <Field label={t('fees.reason')}>
          {(id) => (
            <Textarea id={id} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          )}
        </Field>
        <Button
          block
          disabled={paise === null || reason.trim().length < 3}
          busy={save.isPending}
          onClick={() => save.mutate()}
        >
          {t('common.save')}
        </Button>
      </div>
    </Dialog>
  );
}

export function VoidDialog({
  studentId,
  payment,
  onClose,
}: {
  studentId: string;
  payment: Payment;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const invalidate = useInvalidateMoney(studentId);
  const [reason, setReason] = useState('');
  const save = useMutation({
    mutationFn: () => api.post(`/payments/${payment.id}/void`, { reason }),
    onSuccess: async () => {
      toast.show(t('fees.paymentVoided'));
      await invalidate();
      onClose();
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });
  return (
    <ConfirmDialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('fees.voidPayment')}
      confirmLabel={t('fees.voidPayment')}
      danger
      busy={save.isPending}
      onConfirm={() => reason.trim().length >= 3 && save.mutate()}
    >
      <p className="mb-3">
        {t('fees.voidConfirm', {
          amount: formatINR(payment.amount_paise),
          invoice: payment.invoice?.invoice_no ?? '',
        })}
      </p>
      <Field label={t('fees.reason')}>
        {(id) => (
          <Textarea id={id} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
        )}
      </Field>
    </ConfirmDialog>
  );
}
