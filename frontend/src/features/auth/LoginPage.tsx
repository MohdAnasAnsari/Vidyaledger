import { zodResolver } from '@hookform/resolvers/zod';
import * as Tabs from '@radix-ui/react-tabs';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { z } from 'zod';
import { Button, Field, Input, Notice } from '../../components/ui';
import { ApiError } from '../../lib/api';
import { otherLanguage } from '../../lib/i18n';
import { isServerReady, whenServerReady } from '../../lib/serverWake';
import { ServerStatus } from '../health/ServerStatus';
import type { LoginKind, SchoolBrief } from './types';
import { useAuth } from './useAuth';

function normalisePhone(value: string): string {
  let digits = value.replace(/\D/g, '');
  if (digits.length === 12 && digits.startsWith('91')) digits = digits.slice(2);
  if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1);
  return digits;
}

export function LoginPage() {
  const { t, i18n } = useTranslation();
  const { login } = useAuth();
  const navigate = useNavigate();
  const [kind, setKind] = useState<LoginKind>('student');
  const [schools, setSchools] = useState<SchoolBrief[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(false);

  const schema = z.object({
    phone: z
      .string()
      .transform(normalisePhone)
      .refine((v) => /^[6-9]\d{9}$/.test(v), t('login.phoneInvalid')),
    secret:
      kind === 'student'
        ? z.string().regex(/^\d{6}$/, t('login.pinInvalid'))
        : z.string().min(1, t('login.passwordRequired')),
  });
  type FormIn = z.input<typeof schema>;
  type FormOut = z.output<typeof schema>;

  const form = useForm<FormIn, unknown, FormOut>({
    resolver: zodResolver(schema),
    defaultValues: { phone: '', secret: '' },
  });

  const submit = async (values: FormOut, schoolCode?: string) => {
    setError(null);
    if (!navigator.onLine) {
      setError(t('server.offline'));
      return;
    }
    for (let attempt = 0; attempt < 4; attempt += 1) {
      if (!isServerReady()) {
        // Asleep: keep the button busy and log in by itself once the server answers.
        setWaiting(true);
        await whenServerReady();
      }
      setWaiting(false);
      try {
        const result = await login({
          kind,
          phone: values.phone,
          secret: values.secret,
          schoolCode,
        });
        if (result) {
          setSchools(result.chooseSchool);
          return;
        }
        void navigate('/', { replace: true });
        return;
      } catch (e) {
        if (e instanceof ApiError && e.isWaking) continue; // fell asleep again: wait once more
        setError(e instanceof ApiError ? e.message : t('common.unexpectedError'));
        return;
      }
    }
    setWaiting(false);
    setError(t('server.unreachable'));
  };

  const switchKind = (value: string) => {
    setKind(value as LoginKind);
    setSchools(null);
    setError(null);
    form.reset({ phone: form.getValues('phone'), secret: '' });
  };

  const { errors, isSubmitting } = form.formState;

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-4 pt-[calc(2rem+env(safe-area-inset-top))] pb-8">
      <div className="mb-6 flex flex-col items-center gap-3 text-center">
        <img src="/logo.svg" alt="" width={64} height={64} className="h-16 w-16 rounded-2xl" />
        <h1 className="text-2xl font-bold">{t('app.name')}</h1>
        <p className="text-slate-700">{t('app.tagline')}</p>
      </div>

      <div className="mb-4">
        <ServerStatus compact />
      </div>

      <Tabs.Root value={kind} onValueChange={switchKind}>
        <Tabs.List
          aria-label={t('login.whoAreYou')}
          className="mb-4 grid grid-cols-2 rounded-xl bg-slate-200 p-1"
        >
          {(['student', 'staff'] as const).map((value) => (
            <Tabs.Trigger
              key={value}
              value={value}
              className="min-h-11 rounded-lg text-sm font-semibold text-slate-700 data-[state=active]:bg-white data-[state=active]:text-indigo-800 data-[state=active]:shadow"
            >
              {t(value === 'student' ? 'login.student' : 'login.staff')}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
      </Tabs.Root>

      <form
        noValidate
        className="space-y-4"
        onSubmit={form.handleSubmit((values) => submit(values))}
      >
        <Field label={t('login.phone')} error={errors.phone?.message}>
          {(id, describedBy) => (
            <Input
              id={id}
              type="tel"
              inputMode="numeric"
              autoComplete="tel-national"
              placeholder="98765 43210"
              aria-describedby={describedBy}
              aria-invalid={Boolean(errors.phone)}
              {...form.register('phone')}
            />
          )}
        </Field>
        <Field
          label={t(kind === 'student' ? 'login.pin' : 'login.password')}
          error={errors.secret?.message}
        >
          {(id, describedBy) => (
            <Input
              id={id}
              type="password"
              inputMode={kind === 'student' ? 'numeric' : 'text'}
              maxLength={kind === 'student' ? 6 : 128}
              autoComplete="current-password"
              aria-describedby={describedBy}
              aria-invalid={Boolean(errors.secret)}
              {...form.register('secret')}
            />
          )}
        </Field>

        {waiting && <Notice>{t('server.loginWhenReady')}</Notice>}
        {error && (
          <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-red-800">
            {error}
          </p>
        )}

        {schools ? (
          <div className="space-y-2">
            <p className="font-medium">{t('login.chooseSchool')}</p>
            {schools.map((school) => (
              <Button
                key={school.code}
                variant="secondary"
                block
                busy={isSubmitting}
                onClick={form.handleSubmit((values) => submit(values, school.code))}
              >
                {school.name}
              </Button>
            ))}
          </div>
        ) : (
          <Button type="submit" block busy={isSubmitting}>
            {t('login.submit')}
          </Button>
        )}
      </form>

      <p className="mt-4 text-center text-sm text-slate-600">
        {t(kind === 'student' ? 'login.studentHelp' : 'login.staffHelp')}
      </p>

      <div className="mt-auto pt-8 text-center">
        <Button
          variant="ghost"
          lang={otherLanguage(i18n.language)}
          onClick={() => void i18n.changeLanguage(otherLanguage(i18n.language))}
        >
          {t('language.switchTo')}
        </Button>
      </div>
    </div>
  );
}
