import { useTranslation } from 'react-i18next';
import { Badge, Button, Card, EmptyState } from '../../components/ui';
import { formatDate, formatINR, formatMonth } from '../../lib/format';
import type { Due, DueStatus, Ledger, Payment } from './api';
import { InvoiceActions } from './InvoiceActions';

const tones: Record<DueStatus, 'green' | 'amber' | 'red' | 'slate'> = {
  PAID: 'green',
  PARTIAL: 'amber',
  DUE: 'red',
  WAIVED: 'slate',
  VOID: 'slate',
};

export function DueChip({ status }: { status: DueStatus }) {
  const { t } = useTranslation();
  return <Badge tone={tones[status]}>{t(`fees.status.${status}`)}</Badge>;
}

export function LedgerSummary({ ledger }: { ledger: Ledger }) {
  const { t } = useTranslation();
  return (
    <div className="grid grid-cols-2 gap-3">
      <Card>
        <p className="text-sm text-slate-600">{t('fees.totalPending')}</p>
        <p
          className={`text-xl font-bold ${ledger.total_pending_paise > 0 ? 'text-red-700' : 'text-emerald-700'}`}
        >
          {formatINR(ledger.total_pending_paise)}
        </p>
      </Card>
      <Card>
        <p className="text-sm text-slate-600">{t('fees.credit')}</p>
        <p className="text-xl font-bold">{formatINR(ledger.credit_paise)}</p>
      </Card>
    </div>
  );
}

export function MonthList({ dues, onAdjust }: { dues: Due[]; onAdjust?: (due: Due) => void }) {
  const { t } = useTranslation();
  if (dues.length === 0) return <EmptyState title={t('fees.noDues')} />;
  return (
    <ul className="space-y-2">
      {dues.map((due) => (
        <Card as="li" key={due.id} className="p-0">
          <details>
            <summary className="flex min-h-14 cursor-pointer list-none items-center justify-between gap-3 px-4 py-3">
              <span className="font-semibold">{formatMonth(due.month)}</span>
              <span className="flex items-center gap-2">
                <span className="text-right">
                  <span className="block font-medium">{formatINR(due.final_amount_paise)}</span>
                  {due.outstanding_paise > 0 && due.status !== 'DUE' && (
                    <span className="block text-xs text-red-700">
                      {t('fees.left', { amount: formatINR(due.outstanding_paise) })}
                    </span>
                  )}
                </span>
                <DueChip status={due.status} />
              </span>
            </summary>
            <div className="space-y-1 border-t border-slate-100 px-4 py-3 text-sm">
              {due.lines.map((line, i) => (
                <div key={i} className="flex justify-between text-slate-700">
                  <span>{line.description}</span>
                  <span>{formatINR(line.amount_paise)}</span>
                </div>
              ))}
              {due.override_reason && (
                <p className="text-amber-800">
                  {t('fees.adjusted', {
                    from: formatINR(due.computed_amount_paise),
                    reason: due.override_reason,
                  })}
                </p>
              )}
              <div className="flex justify-between font-medium">
                <span>{t('fees.paid')}</span>
                <span>{formatINR(due.paid_amount_paise)}</span>
              </div>
              {onAdjust && (
                <Button variant="ghost" className="-ml-4" onClick={() => onAdjust(due)}>
                  {t('fees.adjust')}
                </Button>
              )}
            </div>
          </details>
        </Card>
      ))}
    </ul>
  );
}

export function PaymentList({
  payments,
  onVoid,
}: {
  payments: Payment[];
  onVoid?: (payment: Payment) => void;
}) {
  const { t } = useTranslation();
  if (payments.length === 0) return <EmptyState title={t('fees.noPayments')} />;
  return (
    <ul className="space-y-2">
      {payments.map((p) => (
        <Card as="li" key={p.id}>
          <div className="flex items-start justify-between gap-2">
            <div>
              <p
                className={`text-lg font-semibold ${p.status === 'VOID' ? 'text-slate-400 line-through' : ''}`}
              >
                {formatINR(p.amount_paise)}
              </p>
              <p className="text-sm text-slate-600">
                {formatDate(p.paid_on)} · {t(`fees.mode.${p.mode}`)}
                {p.invoice ? ` · ${p.invoice.invoice_no}` : ''}
              </p>
              {p.allocations.length > 0 && (
                <p className="text-xs text-slate-500">
                  {p.allocations.map((a) => formatMonth(a.month)).join(', ')}
                </p>
              )}
              {p.status === 'VOID' && (
                <p className="text-sm text-red-700">
                  {t('fees.voided')}: {p.void_reason}
                </p>
              )}
            </div>
            {p.status === 'VOID' && <Badge tone="red">{t('fees.void')}</Badge>}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {p.invoice && <InvoiceActions invoice={p.invoice} />}
            {onVoid && p.status === 'ACTIVE' && (
              <Button variant="ghost" className="text-red-700" onClick={() => onVoid(p)}>
                {t('fees.voidPayment')}
              </Button>
            )}
          </div>
        </Card>
      ))}
    </ul>
  );
}
