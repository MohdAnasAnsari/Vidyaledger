import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router';
import { Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  Field,
  Notice,
  PageHeader,
  Skeleton,
  Textarea,
} from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { formatDateTime } from '../../lib/format';
import type { IntakeSubmission, StudentCreated } from '../students/api';
import { toPayload, type StudentFormValues } from '../students/form';
import { PinDialog } from '../students/PinDialog';
import { StudentForm } from '../students/StudentForm';

export function IntakeReviewPage() {
  const { t } = useTranslation();
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<StudentCreated | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');

  const item = useQuery({
    queryKey: ['intake-item', id],
    queryFn: ({ signal }) => api.get<IntakeSubmission>(`/intake/${id}`, undefined, signal),
  });
  const reject = useMutation({
    mutationFn: () => api.post(`/intake/${id}/reject`, { reason }),
    onSuccess: async () => {
      toast.show(t('intake.rejected'));
      await queryClient.invalidateQueries({ queryKey: ['intake'] });
      void navigate('/intake', { replace: true });
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });

  if (item.isPending) return <Skeleton lines={5} />;
  if (item.isError)
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void item.refetch()} />;
  const sub = item.data;
  const n = sub.normalized;
  const reviewable = sub.status === 'PENDING' || sub.status === 'DUPLICATE';

  const approve = async (values: StudentFormValues) => {
    setError(null);
    setServerErrors({});
    try {
      const result = await api.post<StudentCreated>(`/intake/${id}/approve`, {
        ...toPayload(values),
        consent_confirmed: values.consent_confirmed,
      });
      await queryClient.invalidateQueries({ queryKey: ['intake'] });
      await queryClient.invalidateQueries({ queryKey: ['students'] });
      if (result.one_time_pin) setCreated(result);
      else {
        toast.show(t('students.linkedExisting', { phone: result.login_phone ?? '' }));
        void navigate(`/students/${result.student.id}`, { replace: true });
      }
    } catch (e) {
      if (e instanceof ApiError) {
        setServerErrors(e.fieldErrors());
        setError(e.message);
      } else setError(t('common.unexpectedError'));
    }
  };

  return (
    <section className="space-y-4">
      <PageHeader
        title={n.full_name || t('intake.title')}
        action={<Badge>{t(`intake.status.${sub.status}`)}</Badge>}
      />
      <p className="text-sm text-slate-600">
        {t('intake.submitted')}: {formatDateTime(sub.submitted_at)}
      </p>
      {sub.validation_errors.length > 0 && (
        <Notice>
          <p className="font-semibold">{t('intake.fixThese')}</p>
          <ul className="mt-1 list-disc pl-5">
            {sub.validation_errors.map((e, i) => (
              <li key={i}>{e.message}</li>
            ))}
          </ul>
        </Notice>
      )}
      {sub.duplicate_student_ids.length > 0 && <Notice>{t('intake.duplicateNote')}</Notice>}
      {sub.status === 'REJECTED' && (
        <Notice>
          {t('intake.rejectedBy', { name: sub.reviewed_by_name ?? '—' })}: {sub.reject_reason}
        </Notice>
      )}

      {reviewable ? (
        <Card>
          <StudentForm
            mode="intake"
            consentAlreadyGiven={sub.consent_given_at !== null}
            submitLabel={t('intake.approve')}
            serverErrors={serverErrors}
            initial={{
              full_name: n.full_name ?? '',
              father_name: n.father_name ?? '',
              father_phone: n.father_phone ?? '',
              student_phone: n.student_phone ?? '',
              class_id: sub.suggested_class_id ?? '',
              subject_ids: sub.suggested_subject_ids,
              join_date: n.join_date ?? '',
              dob: n.dob ?? '',
              address: n.address ?? '',
            }}
            onSubmit={approve}
          />
          {error && (
            <p role="alert" className="mt-3 text-red-700">
              {error}
            </p>
          )}
          <Button
            variant="ghost"
            block
            className="mt-2 text-red-700"
            onClick={() => setRejecting(true)}
          >
            {t('intake.reject')}
          </Button>
        </Card>
      ) : (
        sub.student_id && (
          <Button
            variant="secondary"
            onClick={() => void navigate(`/students/${sub.student_id ?? ''}`)}
          >
            {t('intake.openStudent')}
          </Button>
        )
      )}

      <Dialog open={rejecting} onOpenChange={setRejecting} title={t('intake.reject')}>
        <div className="space-y-3">
          <Field label={t('intake.reason')}>
            {(fid) => (
              <Textarea id={fid} value={reason} onChange={(e) => setReason(e.target.value)} />
            )}
          </Field>
          <Button
            variant="danger"
            block
            disabled={reason.trim().length < 3}
            busy={reject.isPending}
            onClick={() => reject.mutate()}
          >
            {t('intake.reject')}
          </Button>
        </div>
      </Dialog>
      <PinDialog
        pin={created?.one_time_pin ?? null}
        phone={created?.login_phone ?? null}
        onClose={() => {
          const sid = created?.student.id;
          setCreated(null);
          void navigate(sid ? `/students/${sid}` : '/intake', { replace: true });
        }}
      />
    </section>
  );
}
