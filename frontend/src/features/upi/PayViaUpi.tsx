import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import qrcode from 'qrcode-generator';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import { Badge, Button, Card, Field, Input, Notice, Select } from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { formatDate, formatINR, formatMonth, parseRupeesToPaise, todayIST } from '../../lib/format';
import type { Due } from '../fees/api';

interface UpiIntent {
  uri: string;
  vpa: string;
  payee_name: string;
  amount_paise: number;
  note: string;
  month: string | null;
}

export interface Claim {
  id: string;
  student_id: string;
  student_name: string | null;
  roll_no: number | null;
  amount_paise: number;
  reference: string;
  paid_on: string;
  months: string[];
  note: string | null;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  claimed_by_name: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  reject_reason: string | null;
  payment_id: string | null;
  created_at: string;
}

const claimTones = { PENDING: 'amber', APPROVED: 'green', REJECTED: 'red' } as const;

export function ClaimChip({ status }: { status: Claim['status'] }) {
  const { t } = useTranslation();
  return <Badge tone={claimTones[status]}>{t(`upi.claimStatus.${status}`)}</Badge>;
}

function QrCode({ text, label }: { text: string; label: string }) {
  const src = useMemo(() => {
    const qr = qrcode(0, 'M');
    qr.addData(text);
    qr.make();
    return qr.createDataURL(6, 2);
  }, [text]);
  return <img src={src} alt={label} className="mx-auto h-48 w-48 [image-rendering:pixelated]" />;
}

function ClaimDialog({
  studentId,
  intent,
  onClose,
}: {
  studentId: string;
  intent: UpiIntent;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [amount, setAmount] = useState((intent.amount_paise / 100).toFixed(2));
  const [reference, setReference] = useState('');
  const [paidOn, setPaidOn] = useState(todayIST());
  const [error, setError] = useState<string | null>(null);
  const paise = parseRupeesToPaise(amount);
  const submit = useMutation({
    mutationFn: () =>
      api.post<Claim>(`/students/${studentId}/payment-claims`, {
        amount_paise: paise,
        reference: reference.trim(),
        paid_on: paidOn,
        months: intent.month ? [intent.month.slice(0, 7)] : [],
      }),
    onSuccess: async () => {
      toast.show(t('upi.claimSent'));
      await queryClient.invalidateQueries({ queryKey: ['payment-claims', studentId] });
      onClose();
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : t('common.unexpectedError')),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('upi.iHavePaid')}
      description={t('upi.claimHint')}
    >
      <form
        noValidate
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          if (paise === null || paise <= 0) return setError(t('fees.amountInvalid'));
          if (!/^[A-Za-z0-9 ]{6,40}$/.test(reference.trim()))
            return setError(t('upi.referenceInvalid'));
          submit.mutate();
        }}
      >
        <Field label={t('fees.amount')}>
          {(id) => (
            <Input
              id={id}
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          )}
        </Field>
        <Field label={t('upi.reference')} hint={t('upi.referenceHint')}>
          {(id) => (
            <Input
              id={id}
              inputMode="numeric"
              autoComplete="off"
              value={reference}
              onChange={(e) => setReference(e.target.value)}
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
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <Button type="submit" block busy={submit.isPending}>
          {t('upi.sendClaim')}
        </Button>
      </form>
    </Dialog>
  );
}

/** Family fees screen: 'Pay via UPI' link/QR and 'I have paid' claims (brief §8.6). */
export function PayViaUpi({ studentId, outstanding }: { studentId: string; outstanding: Due[] }) {
  const { t } = useTranslation();
  const [month, setMonth] = useState('');
  const [claiming, setClaiming] = useState(false);
  const touch = typeof window !== 'undefined' && window.matchMedia('(pointer: coarse)').matches;
  const intent = useQuery({
    queryKey: ['upi-intent', studentId, month],
    queryFn: ({ signal }) =>
      api.get<UpiIntent>(
        `/students/${studentId}/upi-intent`,
        { month: month || undefined },
        signal,
      ),
    enabled: outstanding.length > 0,
    retry: false,
  });
  const claims = useQuery({
    queryKey: ['payment-claims', studentId],
    queryFn: ({ signal }) =>
      api.get<Claim[]>(`/students/${studentId}/payment-claims`, undefined, signal),
  });
  const notConfigured =
    intent.error instanceof ApiError && intent.error.code === 'UPI_NOT_CONFIGURED';

  return (
    <Card className="space-y-3">
      <h2 className="font-semibold">{t('upi.title')}</h2>
      {outstanding.length === 0 ? (
        <p className="text-sm text-slate-600">{t('upi.nothingDue')}</p>
      ) : notConfigured ? (
        <Notice>{t('upi.notConfigured')}</Notice>
      ) : (
        <>
          <Field label={t('upi.whatToPay')}>
            {(id) => (
              <Select id={id} value={month} onChange={(e) => setMonth(e.target.value)}>
                <option value="">{t('upi.allPending')}</option>
                {outstanding.map((d) => (
                  <option key={d.month} value={d.month.slice(0, 7)}>
                    {formatMonth(d.month)} · {formatINR(d.outstanding_paise)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {intent.data && (
            <>
              <a
                href={intent.data.uri}
                className="flex min-h-12 items-center justify-center rounded-xl bg-indigo-700 px-4 font-semibold text-white"
              >
                {t('upi.payAmount', { amount: formatINR(intent.data.amount_paise) })}
              </a>
              {!touch && (
                <div className="text-center">
                  <QrCode text={intent.data.uri} label={t('upi.qrLabel')} />
                  <p className="text-sm text-slate-600">
                    {t('upi.scan', { vpa: intent.data.vpa })}
                  </p>
                </div>
              )}
              <p className="text-xs text-slate-600">
                {t('upi.noteLine', { note: intent.data.note })}
              </p>
              <Button variant="secondary" block onClick={() => setClaiming(true)}>
                {t('upi.iHavePaid')}
              </Button>
              {claiming && (
                <ClaimDialog
                  studentId={studentId}
                  intent={intent.data}
                  onClose={() => setClaiming(false)}
                />
              )}
            </>
          )}
        </>
      )}
      {claims.data && claims.data.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold">{t('upi.myClaims')}</h3>
          <ul className="divide-y divide-slate-100">
            {claims.data.map((c) => (
              <li key={c.id} className="py-2">
                <div className="flex items-center justify-between gap-2">
                  <span>
                    {formatINR(c.amount_paise)} · {formatDate(c.paid_on)}
                  </span>
                  <ClaimChip status={c.status} />
                </div>
                <p className="text-xs text-slate-600">
                  {t('upi.refShort', { ref: c.reference })}
                  {c.reject_reason && ` · ${c.reject_reason}`}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
