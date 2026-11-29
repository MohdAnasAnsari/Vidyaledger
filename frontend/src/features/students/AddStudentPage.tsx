import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useToast } from '../../components/toast';
import { Card, PageHeader } from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import type { StudentCreated } from './api';
import { toPayload, type StudentFormValues } from './form';
import { PinDialog } from './PinDialog';
import { StudentForm } from './StudentForm';

export function AddStudentPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [created, setCreated] = useState<StudentCreated | null>(null);
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const submit = async (values: StudentFormValues) => {
    setError(null);
    setServerErrors({});
    try {
      const result = await api.post<StudentCreated>('/students', {
        ...toPayload(values),
        consent_confirmed: values.consent_confirmed,
        activate: !values.save_as_draft,
      });
      await queryClient.invalidateQueries({ queryKey: ['students'] });
      await queryClient.invalidateQueries({ queryKey: ['classes'] });
      if (result.one_time_pin) {
        setCreated(result);
      } else {
        toast.show(
          result.login_existing
            ? t('students.linkedExisting', { phone: result.login_phone ?? '' })
            : t('students.savedDraft'),
        );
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
    <section>
      <PageHeader title={t('students.add')} />
      <Card>
        <StudentForm
          mode="add"
          submitLabel={t('students.save')}
          serverErrors={serverErrors}
          onSubmit={submit}
        />
        {error && (
          <p role="alert" className="mt-3 text-red-700">
            {error}
          </p>
        )}
      </Card>
      <PinDialog
        pin={created?.one_time_pin ?? null}
        phone={created?.login_phone ?? null}
        onClose={() => {
          const id = created?.student.id;
          setCreated(null);
          if (id) void navigate(`/students/${id}`, { replace: true });
        }}
      />
    </section>
  );
}
