import { zodResolver } from '@hookform/resolvers/zod';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { ConfirmDialog, Dialog, SecretRevealDialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Skeleton,
} from '../../components/ui';
import { ApiError, api, type Page } from '../../lib/api';
import { formatDateTime } from '../../lib/format';

export interface Teacher {
  id: string;
  full_name: string;
  phone: string;
  is_active: boolean;
  must_change_secret: boolean;
  last_login_at: string | null;
}

interface TeacherWithSecret extends Teacher {
  temporary_password: string;
}

function TeacherForm({
  initial,
  onDone,
}: {
  initial?: Teacher;
  onDone: (created?: TeacherWithSecret) => void;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const schema = z.object({
    full_name: z.string().trim().min(2, t('common.required')),
    phone: z
      .string()
      .transform((v) => v.replace(/\D/g, '').replace(/^(91|0)(?=\d{10}$)/, ''))
      .refine((v) => /^[6-9]\d{9}$/.test(v), t('login.phoneInvalid')),
  });
  type In = z.input<typeof schema>;
  type Out = z.output<typeof schema>;
  const form = useForm<In, unknown, Out>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: initial?.full_name ?? '', phone: initial?.phone ?? '' },
  });
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (values: Out) => {
    setError(null);
    try {
      if (initial) {
        await api.patch(`/teachers/${initial.id}`, values);
        onDone();
      } else {
        onDone(await api.post<TeacherWithSecret>('/teachers', values));
      }
      await queryClient.invalidateQueries({ queryKey: ['teachers'] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('common.unexpectedError'));
    }
  };
  const { errors, isSubmitting } = form.formState;

  return (
    <form noValidate className="space-y-4" onSubmit={form.handleSubmit(onSubmit)}>
      <Field label={t('teachers.name')} error={errors.full_name?.message}>
        {(id, d) => (
          <Input id={id} aria-describedby={d} autoComplete="name" {...form.register('full_name')} />
        )}
      </Field>
      <Field label={t('login.phone')} error={errors.phone?.message}>
        {(id, d) => (
          <Input
            id={id}
            aria-describedby={d}
            type="tel"
            inputMode="numeric"
            {...form.register('phone')}
          />
        )}
      </Field>
      {error && (
        <p role="alert" className="text-red-700">
          {error}
        </p>
      )}
      <Button type="submit" block busy={isSubmitting}>
        {initial ? t('common.save') : t('teachers.add')}
      </Button>
    </form>
  );
}

type Pending = { kind: 'reset'; teacher: Teacher } | { kind: 'toggle'; teacher: Teacher } | null;

export function TeachersPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Teacher | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [secret, setSecret] = useState<{ name: string; value: string } | null>(null);

  const list = useQuery({
    queryKey: ['teachers', search, page],
    queryFn: ({ signal }) =>
      api.get<Page<Teacher>>('/teachers', { search, page, limit: 20 }, signal),
    placeholderData: keepPreviousData,
  });

  const action = useMutation({
    mutationFn: async (p: NonNullable<Pending>) => {
      if (p.kind === 'reset') {
        return api.post<TeacherWithSecret>(`/teachers/${p.teacher.id}/reset-password`);
      }
      await api.patch(`/teachers/${p.teacher.id}`, { is_active: !p.teacher.is_active });
      return null;
    },
    onSuccess: async (result, p) => {
      setPending(null);
      if (result) setSecret({ name: result.full_name, value: result.temporary_password });
      else toast.show(t(p.teacher.is_active ? 'teachers.deactivated' : 'teachers.activated'));
      await queryClient.invalidateQueries({ queryKey: ['teachers'] });
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });

  const data = list.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;

  return (
    <section>
      <PageHeader
        title={t('more.teachers')}
        action={<Button onClick={() => setAdding(true)}>{t('teachers.add')}</Button>}
      />
      <div className="mb-4">
        <Input
          type="search"
          aria-label={t('common.search')}
          placeholder={t('teachers.searchPlaceholder')}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>

      {list.isPending && <Skeleton />}
      {list.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void list.refetch()} />
      )}
      {data?.items.length === 0 && <EmptyState title={t('teachers.empty')} />}

      <ul className="space-y-3">
        {data?.items.map((teacher) => (
          <Card as="li" key={teacher.id}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="font-semibold">{teacher.full_name}</p>
                <p className="text-sm text-slate-600">{teacher.phone}</p>
                <p className="text-xs text-slate-500">
                  {t('teachers.lastLogin')}: {formatDateTime(teacher.last_login_at)}
                </p>
              </div>
              <div className="flex gap-1">
                {teacher.is_active ? (
                  <Badge tone="green">{t('teachers.active')}</Badge>
                ) : (
                  <Badge tone="red">{t('teachers.inactive')}</Badge>
                )}
                {teacher.must_change_secret && (
                  <Badge tone="amber">{t('teachers.mustChange')}</Badge>
                )}
              </div>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="secondary" onClick={() => setEditing(teacher)}>
                {t('common.edit')}
              </Button>
              <Button variant="secondary" onClick={() => setPending({ kind: 'reset', teacher })}>
                {t('teachers.resetPassword')}
              </Button>
              <Button
                variant={teacher.is_active ? 'danger' : 'secondary'}
                onClick={() => setPending({ kind: 'toggle', teacher })}
              >
                {teacher.is_active ? t('teachers.deactivate') : t('teachers.activate')}
              </Button>
            </div>
          </Card>
        ))}
      </ul>

      {totalPages > 1 && (
        <div className="mt-4 flex items-center justify-between">
          <Button variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            {t('common.previous')}
          </Button>
          <span className="text-sm text-slate-600">
            {page} / {totalPages}
          </span>
          <Button
            variant="secondary"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
          >
            {t('common.next')}
          </Button>
        </div>
      )}

      <Dialog open={adding} onOpenChange={setAdding} title={t('teachers.add')}>
        <TeacherForm
          onDone={(created) => {
            setAdding(false);
            if (created) setSecret({ name: created.full_name, value: created.temporary_password });
          }}
        />
      </Dialog>
      <Dialog
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={t('teachers.edit')}
      >
        {editing && (
          <TeacherForm
            initial={editing}
            onDone={() => {
              setEditing(null);
              toast.show(t('common.saved'));
            }}
          />
        )}
      </Dialog>
      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => !open && setPending(null)}
        title={
          pending?.kind === 'reset'
            ? t('teachers.resetPassword')
            : pending?.teacher.is_active
              ? t('teachers.deactivate')
              : t('teachers.activate')
        }
        confirmLabel={t('common.confirm')}
        danger={pending?.kind === 'toggle' && pending.teacher.is_active}
        busy={action.isPending}
        onConfirm={() => pending && action.mutate(pending)}
      >
        {pending?.kind === 'reset'
          ? t('teachers.resetConfirm', { name: pending.teacher.full_name })
          : pending?.teacher.is_active
            ? t('teachers.deactivateConfirm', { name: pending.teacher.full_name })
            : t('teachers.activateConfirm', { name: pending?.teacher.full_name ?? '' })}
      </ConfirmDialog>
      <SecretRevealDialog
        open={secret !== null}
        onClose={() => setSecret(null)}
        title={t('teachers.tempPasswordTitle', { name: secret?.name ?? '' })}
        secret={secret?.value ?? ''}
        note={t('teachers.tempPasswordNote')}
      />
    </section>
  );
}
