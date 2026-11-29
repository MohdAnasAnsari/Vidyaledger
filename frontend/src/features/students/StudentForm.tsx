import { zodResolver } from '@hookform/resolvers/zod';
import { useForm, useWatch } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { Button, Field, Input, Select, Textarea } from '../../components/ui';
import { todayIST } from '../../lib/format';
import { ErrorBanner, Skeleton } from '../../components/ui';
import { useClasses, type SchoolClass } from '../academics/api';
import { PHONE, cleanPhone, type StudentFormValues } from './form';

interface Props {
  initial?: Partial<StudentFormValues>;
  submitLabel: string;
  /** In-app add: show consent (required) and "save as draft". Intake: consent only if missing. */
  mode: 'add' | 'intake';
  consentAlreadyGiven?: boolean;
  serverErrors?: Record<string, string>;
  onSubmit: (values: StudentFormValues) => Promise<void>;
}

function StudentFormInner({
  classes,
  initial,
  submitLabel,
  mode,
  consentAlreadyGiven = false,
  serverErrors = {},
  onSubmit,
}: Props & { classes: SchoolClass[] }) {
  const { t } = useTranslation();
  const needsConsent = mode === 'add' || !consentAlreadyGiven;

  const schema = z
    .object({
      full_name: z.string().trim().min(2, t('common.required')),
      father_name: z.string().trim().min(2, t('common.required')),
      father_phone: z.string().refine((v) => PHONE.test(cleanPhone(v)), t('login.phoneInvalid')),
      student_phone: z
        .string()
        .refine((v) => !v.trim() || PHONE.test(cleanPhone(v)), t('login.phoneInvalid')),
      class_id: z.string().min(1, t('common.required')),
      subject_ids: z.array(z.string()),
      join_date: z.string().min(1, t('common.required')),
      dob: z.string(),
      address: z.string().max(400),
      roll_no: z
        .string()
        .refine((v) => !v.trim() || /^\d{1,4}$/.test(v.trim()), t('students.rollInvalid')),
      consent_confirmed: z.boolean(),
      save_as_draft: z.boolean(),
    })
    .refine((v) => !needsConsent || v.consent_confirmed, {
      path: ['consent_confirmed'],
      error: t('students.consentRequired'),
    });

  const form = useForm<StudentFormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      full_name: '',
      father_name: '',
      father_phone: '',
      student_phone: '',
      class_id: '',
      subject_ids: [],
      join_date: todayIST(),
      dob: '',
      address: '',
      roll_no: '',
      consent_confirmed: false,
      save_as_draft: false,
      ...initial,
    },
  });
  const { errors, isSubmitting } = form.formState;
  const classId = useWatch({ control: form.control, name: 'class_id' });
  const offered = classes.find((c) => c.id === classId)?.subjects ?? [];
  const err = (name: keyof StudentFormValues) => errors[name]?.message ?? serverErrors[name];

  return (
    <form noValidate className="space-y-4" onSubmit={form.handleSubmit(onSubmit)}>
      <Field label={t('students.fullName')} error={err('full_name')}>
        {(id, d) => <Input id={id} aria-describedby={d} {...form.register('full_name')} />}
      </Field>
      <Field label={t('students.fatherName')} error={err('father_name')}>
        {(id, d) => <Input id={id} aria-describedby={d} {...form.register('father_name')} />}
      </Field>
      <Field
        label={t('students.fatherPhone')}
        hint={t('students.fatherPhoneHint')}
        error={err('father_phone')}
      >
        {(id, d) => (
          <Input
            id={id}
            aria-describedby={d}
            type="tel"
            inputMode="numeric"
            {...form.register('father_phone')}
          />
        )}
      </Field>
      <Field label={t('students.studentPhone')} error={err('student_phone')}>
        {(id, d) => (
          <Input
            id={id}
            aria-describedby={d}
            type="tel"
            inputMode="numeric"
            {...form.register('student_phone')}
          />
        )}
      </Field>
      <Field label={t('students.class')} error={err('class_id')}>
        {(id, d) => (
          <Select
            id={id}
            aria-describedby={d}
            {...form.register('class_id', { onChange: () => form.setValue('subject_ids', []) })}
          >
            <option value="">{t('students.chooseClass')}</option>
            {classes.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {classId && (
        <fieldset>
          <legend className="mb-2 text-sm font-medium">{t('students.subjects')}</legend>
          {offered.length === 0 ? (
            <p className="text-sm text-slate-600">{t('students.noSubjectsInClass')}</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {offered.map((s) => (
                <label
                  key={s.id}
                  className="flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-3"
                >
                  <input type="checkbox" value={s.id} {...form.register('subject_ids')} />
                  {s.name}
                </label>
              ))}
            </div>
          )}
          {serverErrors.subject_ids && (
            <p className="mt-1 text-sm text-red-700">{serverErrors.subject_ids}</p>
          )}
        </fieldset>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t('students.joinDate')} error={err('join_date')}>
          {(id, d) => (
            <Input id={id} aria-describedby={d} type="date" {...form.register('join_date')} />
          )}
        </Field>
        <Field label={t('students.dob')} error={err('dob')}>
          {(id, d) => <Input id={id} aria-describedby={d} type="date" {...form.register('dob')} />}
        </Field>
      </div>
      <Field label={t('students.rollNo')} hint={t('students.rollNoHint')} error={err('roll_no')}>
        {(id, d) => (
          <Input id={id} aria-describedby={d} inputMode="numeric" {...form.register('roll_no')} />
        )}
      </Field>
      <Field label={t('students.address')} error={err('address')}>
        {(id, d) => (
          <Textarea id={id} aria-describedby={d} rows={2} {...form.register('address')} />
        )}
      </Field>

      {needsConsent && (
        <div>
          <label className="flex min-h-11 items-start gap-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5"
              {...form.register('consent_confirmed')}
            />
            <span className="text-sm text-slate-800">{t('students.consentLabel')}</span>
          </label>
          {err('consent_confirmed') && (
            <p role="alert" className="text-sm text-red-700">
              {err('consent_confirmed')}
            </p>
          )}
        </div>
      )}
      {mode === 'add' && (
        <label className="flex min-h-11 items-center gap-3">
          <input type="checkbox" className="h-5 w-5" {...form.register('save_as_draft')} />
          <span className="text-sm text-slate-800">{t('students.saveAsDraft')}</span>
        </label>
      )}
      <Button type="submit" block busy={isSubmitting}>
        {submitLabel}
      </Button>
    </form>
  );
}

/** Renders once classes are loaded, so default values (e.g. a suggested class) apply. */
export function StudentForm(props: Props) {
  const { t } = useTranslation();
  const classes = useClasses();
  if (classes.isPending) return <Skeleton lines={5} />;
  if (classes.isError) {
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void classes.refetch()} />;
  }
  return <StudentFormInner {...props} classes={classes.data} />;
}
