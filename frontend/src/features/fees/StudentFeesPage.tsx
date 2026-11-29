import * as Tabs from '@radix-ui/react-tabs';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router';
import { useToast } from '../../components/toast';
import { Button, ErrorBanner, Notice, PageHeader, Skeleton } from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { formatMonth } from '../../lib/format';
import { useAuth, useFeature, useMe } from '../auth/useAuth';
import { useStudent } from '../students/api';
import { PayViaUpi } from '../upi/PayViaUpi';
import { useLedger, usePayments, type Due, type Payment } from './api';
import { LedgerSummary, MonthList, PaymentList } from './LedgerView';
import { OverrideDialog, RecordPaymentDialog, VoidDialog } from './PaymentDialogs';

function FeesBody({ studentId, studentName }: { studentId: string; studentName: string }) {
  const { t } = useTranslation();
  const me = useMe();
  const toast = useToast();
  const queryClient = useQueryClient();
  const ledger = useLedger(studentId);
  const payments = usePayments(studentId);
  const isHM = me.role === 'HEADMASTER';
  const upiOn = useFeature('upi_pay_link');
  const [paying, setPaying] = useState(false);
  const [adjusting, setAdjusting] = useState<Due | null>(null);
  const [voiding, setVoiding] = useState<Payment | null>(null);

  const backfill = useMutation({
    mutationFn: () => api.post(`/students/${studentId}/dues/generate-from-join`),
    onSuccess: async () => {
      toast.show(t('fees.backfilled'));
      await queryClient.invalidateQueries({ queryKey: ['ledger', studentId] });
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });

  if (ledger.isPending) return <Skeleton lines={4} />;
  if (ledger.isError)
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void ledger.refetch()} />;
  const data = ledger.data;
  const outstanding = data.dues
    .filter((d) => d.outstanding_paise > 0)
    .sort((a, b) => a.month.localeCompare(b.month));

  return (
    <div className="space-y-4">
      <LedgerSummary ledger={data} />
      {isHM && (
        <Button block onClick={() => setPaying(true)}>
          {t('fees.recordPayment')}
        </Button>
      )}
      {isHM && data.missing_months.length > 0 && (
        <Notice>
          <p>
            {t('fees.missingMonths', {
              months: data.missing_months.map((m) => formatMonth(m)).join(', '),
            })}
          </p>
          <Button
            variant="secondary"
            className="mt-2"
            busy={backfill.isPending}
            onClick={() => backfill.mutate()}
          >
            {t('fees.generateFromJoin')}
          </Button>
        </Notice>
      )}
      {upiOn && me.role === 'STUDENT' && (
        <PayViaUpi studentId={studentId} outstanding={outstanding} />
      )}
      <Tabs.Root defaultValue="months">
        <Tabs.List className="mb-3 grid grid-cols-2 rounded-xl bg-slate-200 p-1">
          {(['months', 'payments'] as const).map((v) => (
            <Tabs.Trigger
              key={v}
              value={v}
              className="min-h-11 rounded-lg text-sm font-semibold text-slate-700 data-[state=active]:bg-white data-[state=active]:text-indigo-800 data-[state=active]:shadow"
            >
              {t(`fees.tab.${v}`)}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="months">
          <MonthList dues={data.dues} onAdjust={isHM ? setAdjusting : undefined} />
        </Tabs.Content>
        <Tabs.Content value="payments">
          {payments.isPending ? (
            <Skeleton />
          ) : (
            <PaymentList payments={payments.data ?? []} onVoid={isHM ? setVoiding : undefined} />
          )}
        </Tabs.Content>
      </Tabs.Root>

      {paying && (
        <RecordPaymentDialog
          studentId={studentId}
          studentName={studentName}
          outstanding={outstanding}
          onClose={() => setPaying(false)}
        />
      )}
      {adjusting && (
        <OverrideDialog studentId={studentId} due={adjusting} onClose={() => setAdjusting(null)} />
      )}
      {voiding && (
        <VoidDialog studentId={studentId} payment={voiding} onClose={() => setVoiding(null)} />
      )}
    </div>
  );
}

/** Staff: /students/:id/fees */
export function StudentFeesPage() {
  const { t } = useTranslation();
  const { id = '' } = useParams();
  const student = useStudent(id);
  return (
    <section>
      <PageHeader
        title={student.data ? t('fees.feesOf', { name: student.data.full_name }) : t('nav.fees')}
      />
      {student.data && <FeesBody studentId={id} studentName={student.data.full_name} />}
      {student.isPending && <Skeleton lines={3} />}
    </section>
  );
}

/** Student/parent: /fees for the selected child. */
export function MyFeesPage() {
  const { t } = useTranslation();
  const me = useMe();
  const { studentId } = useAuth();
  const child = me.students.find((s) => s.id === studentId);
  return (
    <section>
      <PageHeader title={child ? t('fees.feesOf', { name: child.full_name }) : t('nav.fees')} />
      {child ? (
        <FeesBody studentId={child.id} studentName={child.full_name} />
      ) : (
        <Notice>{t('home.noChildLinked')}</Notice>
      )}
    </section>
  );
}
