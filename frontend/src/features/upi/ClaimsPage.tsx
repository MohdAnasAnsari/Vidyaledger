import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { ConfirmDialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { ApiError, api, type Page } from '../../lib/api';
import { formatDate, formatDateTime, formatINR, formatMonth } from '../../lib/format';
import { ClaimChip, type Claim } from './PayViaUpi';

const PAGE = 30;

/** HM: check each 'I have paid' against the bank/UPI statement, then approve or reject. */
export function ClaimsPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Claim['status'] | ''>('PENDING');
  const [page, setPage] = useState(1);
  const [approving, setApproving] = useState<Claim | null>(null);
  const [rejecting, setRejecting] = useState<Claim | null>(null);
  const [reason, setReason] = useState('');

  const list = useQuery({
    queryKey: ['claims', status, page],
    queryFn: ({ signal }) =>
      api.get<Page<Claim>>(
        '/payment-claims',
        { status: status || undefined, page, limit: PAGE },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
  const done = async (message: string) => {
    toast.show(message);
    setApproving(null);
    setRejecting(null);
    setReason('');
    await queryClient.invalidateQueries({ queryKey: ['claims'] });
    await queryClient.invalidateQueries({ queryKey: ['dashboard'] });
  };
  const onError = (e: unknown) =>
    toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
  const approve = useMutation({
    mutationFn: (claim: Claim) => api.post<Claim>(`/payment-claims/${claim.id}/approve`, {}),
    onSuccess: () => done(t('upi.approved')),
    onError,
  });
  const reject = useMutation({
    mutationFn: (claim: Claim) =>
      api.post<Claim>(`/payment-claims/${claim.id}/reject`, { reason: reason.trim() }),
    onSuccess: () => done(t('upi.rejected')),
    onError,
  });
  const data = list.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;

  return (
    <section className="space-y-4">
      <PageHeader title={t('upi.claims')} />
      <p className="text-sm text-slate-600">{t('upi.claimsHint')}</p>
      <Field label={t('upi.show')}>
        {(id) => (
          <Select
            id={id}
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as Claim['status'] | '');
              setPage(1);
            }}
          >
            <option value="PENDING">{t('upi.claimStatus.PENDING')}</option>
            <option value="APPROVED">{t('upi.claimStatus.APPROVED')}</option>
            <option value="REJECTED">{t('upi.claimStatus.REJECTED')}</option>
            <option value="">{t('reports.allStatuses')}</option>
          </Select>
        )}
      </Field>
      {list.isPending && <Skeleton lines={3} />}
      {list.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void list.refetch()} />
      )}
      {data?.items.length === 0 && <EmptyState title={t('upi.noClaims')} />}
      <ul className="space-y-2">
        {data?.items.map((c) => (
          <Card as="li" key={c.id} className="space-y-1">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <Link
                  to={`/students/${c.student_id}?tab=fees`}
                  className="font-semibold text-indigo-700"
                >
                  {c.student_name}
                  {c.roll_no !== null && ` · #${String(c.roll_no)}`}
                </Link>
                <p className="text-lg font-bold">{formatINR(c.amount_paise)}</p>
              </div>
              <ClaimChip status={c.status} />
            </div>
            <p className="text-sm text-slate-700">
              {t('upi.claimLine', { ref: c.reference, date: formatDate(c.paid_on) })}
            </p>
            {c.months.length > 0 && (
              <p className="text-sm text-slate-600">
                {t('upi.forMonths', { months: c.months.map((m) => formatMonth(m)).join(', ') })}
              </p>
            )}
            <p className="text-xs text-slate-500">
              {t('upi.claimedBy', {
                name: c.claimed_by_name ?? '',
                when: formatDateTime(c.created_at),
              })}
            </p>
            {c.reject_reason && <p className="text-sm text-red-700">{c.reject_reason}</p>}
            {c.status === 'PENDING' && (
              <div className="grid grid-cols-2 gap-2 pt-1">
                <Button onClick={() => setApproving(c)}>{t('upi.approve')}</Button>
                <Button variant="secondary" onClick={() => setRejecting(c)}>
                  {t('upi.reject')}
                </Button>
              </div>
            )}
          </Card>
        ))}
      </ul>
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
      {approving && (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setApproving(null)}
          title={t('upi.approveTitle')}
          confirmLabel={t('upi.approve')}
          busy={approve.isPending}
          onConfirm={() => approve.mutate(approving)}
        >
          <p className="text-lg">
            {t('upi.approveText', {
              amount: formatINR(approving.amount_paise),
              name: approving.student_name ?? '',
              ref: approving.reference,
            })}
          </p>
        </ConfirmDialog>
      )}
      {rejecting && (
        <ConfirmDialog
          open
          danger
          onOpenChange={(o) => !o && setRejecting(null)}
          title={t('upi.rejectTitle')}
          confirmLabel={t('upi.reject')}
          busy={reject.isPending}
          onConfirm={() => {
            if (reason.trim().length >= 3) reject.mutate(rejecting);
          }}
        >
          <Field label={t('upi.rejectReason')}>
            {(id) => <Input id={id} value={reason} onChange={(e) => setReason(e.target.value)} />}
          </Field>
        </ConfirmDialog>
      )}
    </section>
  );
}
