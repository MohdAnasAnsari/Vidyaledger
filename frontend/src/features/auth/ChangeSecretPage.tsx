import { zodResolver } from '@hookform/resolvers/zod';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { z } from 'zod';
import { BackButton } from '../../components/BackButton';
import { useToast } from '../../components/toast';
import { Button, Card, Field, Input } from '../../components/ui';
import { ApiError } from '../../lib/api';
import { useAuth, useMe } from './useAuth';

export function ChangeSecretPage() {
  const { t } = useTranslation();
  const me = useMe();
  const { changeSecret, logout } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const isStudent = me.role === 'STUDENT';

  const newRule = isStudent
    ? z.string().regex(/^\d{6}$/, t('login.pinInvalid'))
    : z.string().min(8, t('changeSecret.passwordTooShort'));
  const schema = z
    .object({
      current: z.string().min(1, t('common.required')),
      next: newRule,
      confirm: z.string(),
    })
    .refine((v) => v.next === v.confirm, {
      path: ['confirm'],
      error: t('changeSecret.mismatch'),
    });
  type Values = z.infer<typeof schema>;

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { current: '', next: '', confirm: '' },
  });
  const { errors, isSubmitting } = form.formState;

  const onSubmit = async (values: Values) => {
    setError(null);
    try {
      await changeSecret(values.current, values.next);
      toast.show(t(isStudent ? 'changeSecret.pinChanged' : 'changeSecret.passwordChanged'));
      void navigate('/', { replace: true });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('common.unexpectedError'));
    }
  };

  const secretInput = (name: 'current' | 'next' | 'confirm', label: string) => (
    <Field label={label} error={errors[name]?.message}>
      {(id, describedBy) => (
        <Input
          id={id}
          type="password"
          inputMode={isStudent ? 'numeric' : 'text'}
          maxLength={isStudent ? 6 : 128}
          autoComplete={name === 'current' ? 'current-password' : 'new-password'}
          aria-describedby={describedBy}
          aria-invalid={Boolean(errors[name])}
          {...form.register(name)}
        />
      )}
    </Field>
  );

  return (
    <div className="mx-auto max-w-md px-4 pt-[calc(2rem+env(safe-area-inset-top))] pb-8">
      {!me.must_change_secret && <BackButton fallback="/more" />}
      <Card>
        <h1 className="text-xl font-bold">
          {t(isStudent ? 'changeSecret.titlePin' : 'changeSecret.titlePassword')}
        </h1>
        <p className="mt-1 text-sm text-slate-700">
          {me.must_change_secret ? t('changeSecret.firstLogin') : t('changeSecret.intro')}
        </p>
        <form noValidate className="mt-4 space-y-4" onSubmit={form.handleSubmit(onSubmit)}>
          {secretInput(
            'current',
            t(isStudent ? 'changeSecret.currentPin' : 'changeSecret.currentPassword'),
          )}
          {secretInput('next', t(isStudent ? 'changeSecret.newPin' : 'changeSecret.newPassword'))}
          {secretInput('confirm', t('changeSecret.confirm'))}
          {error && (
            <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-red-800">
              {error}
            </p>
          )}
          <Button type="submit" block busy={isSubmitting}>
            {t('common.save')}
          </Button>
          {me.must_change_secret ? (
            <Button variant="ghost" block onClick={() => void logout()}>
              {t('more.logout')}
            </Button>
          ) : (
            <Button variant="ghost" block onClick={() => void navigate(-1)}>
              {t('common.cancel')}
            </Button>
          )}
        </form>
      </Card>
    </div>
  );
}
