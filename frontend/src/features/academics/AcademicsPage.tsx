import * as Tabs from '@radix-ui/react-tabs';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { ApiError, api, type Page } from '../../lib/api';
import type { Teacher } from '../teachers/TeachersPage';
import { useAssignments, useClasses, useSubjects, type SchoolClass } from './api';

function useErrorToast() {
  const toast = useToast();
  const { t } = useTranslation();
  return (e: unknown) =>
    toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
}

function AddClassDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const onError = useErrorToast();
  const form = useForm({ defaultValues: { name: '', section: '', display_order: '0' } });
  const save = useMutation({
    mutationFn: (v: { name: string; section: string; display_order: string }) =>
      api.post('/classes', {
        name: v.name,
        section: v.section.trim() || null,
        display_order: Number(v.display_order) || 0,
      }),
    onSuccess: async () => {
      form.reset();
      onOpenChange(false);
      await queryClient.invalidateQueries({ queryKey: ['classes'] });
    },
    onError,
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={t('academics.addClass')}>
      <form className="space-y-3" onSubmit={form.handleSubmit((v) => save.mutate(v))}>
        <Field label={t('academics.className')} hint={t('academics.classNameHint')}>
          {(id, d) => (
            <Input id={id} aria-describedby={d} {...form.register('name', { required: true })} />
          )}
        </Field>
        <Field label={t('academics.section')} hint={t('academics.sectionHint')}>
          {(id, d) => (
            <Input id={id} aria-describedby={d} maxLength={10} {...form.register('section')} />
          )}
        </Field>
        <Field label={t('academics.order')}>
          {(id) => <Input id={id} type="number" min={0} {...form.register('display_order')} />}
        </Field>
        <Button type="submit" block busy={save.isPending}>
          {t('common.save')}
        </Button>
      </form>
    </Dialog>
  );
}

function ClassDialog({ cls, onClose }: { cls: SchoolClass; onClose: () => void }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const onError = useErrorToast();
  const subjects = useSubjects();
  const assignments = useAssignments(cls.id);
  const teachers = useQuery({
    queryKey: ['teachers', 'all-active'],
    queryFn: ({ signal }) =>
      api.get<Page<Teacher>>('/teachers', { active: true, limit: 100 }, signal),
  });
  const [selected, setSelected] = useState(() => new Set(cls.subjects.map((s) => s.id)));
  const [teacherId, setTeacherId] = useState('');
  const [subjectId, setSubjectId] = useState('');
  const [classTeacher, setClassTeacher] = useState(false);

  const saveSubjects = useMutation({
    mutationFn: () => api.put(`/classes/${cls.id}/subjects`, { subject_ids: [...selected] }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['classes'] });
    },
    onError,
  });
  const assign = useMutation({
    mutationFn: () =>
      api.post('/teacher-assignments', {
        teacher_user_id: teacherId,
        class_id: cls.id,
        subject_id: subjectId || null,
        is_class_teacher: classTeacher,
      }),
    onSuccess: async () => {
      setTeacherId('');
      setSubjectId('');
      setClassTeacher(false);
      await queryClient.invalidateQueries({ queryKey: ['teacher-assignments'] });
    },
    onError,
  });
  const unassign = useMutation({
    mutationFn: (id: string) => api.del(`/teacher-assignments/${id}`),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['teacher-assignments'] });
    },
    onError,
  });

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('academics.classTitle', { label: cls.label })}
    >
      <div className="space-y-5">
        <section className="space-y-2">
          <h3 className="font-semibold">{t('academics.subjectsOffered')}</h3>
          {subjects.data?.length === 0 && (
            <p className="text-sm text-slate-600">{t('academics.noSubjects')}</p>
          )}
          <div className="flex flex-wrap gap-2">
            {subjects.data?.map((s) => (
              <label
                key={s.id}
                className="flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-3"
              >
                <input
                  type="checkbox"
                  checked={selected.has(s.id)}
                  onChange={(e) => {
                    const next = new Set(selected);
                    if (e.target.checked) next.add(s.id);
                    else next.delete(s.id);
                    setSelected(next);
                  }}
                />
                {s.name}
              </label>
            ))}
          </div>
          <Button
            variant="secondary"
            busy={saveSubjects.isPending}
            onClick={() => saveSubjects.mutate()}
          >
            {t('academics.saveSubjects')}
          </Button>
        </section>

        <section className="space-y-2">
          <h3 className="font-semibold">{t('academics.teachers')}</h3>
          <ul className="divide-y divide-slate-100">
            {assignments.data?.map((a) => (
              <li key={a.id} className="flex min-h-11 items-center justify-between gap-2 py-1">
                <span>
                  {a.teacher_name}
                  {a.subject_name ? ` · ${a.subject_name}` : ''}{' '}
                  {a.is_class_teacher && <Badge tone="indigo">{t('academics.classTeacher')}</Badge>}
                </span>
                <Button variant="ghost" onClick={() => unassign.mutate(a.id)}>
                  {t('academics.remove')}
                </Button>
              </li>
            ))}
          </ul>
          <div className="grid gap-2 sm:grid-cols-2">
            <Select
              aria-label={t('academics.teacher')}
              value={teacherId}
              onChange={(e) => setTeacherId(e.target.value)}
            >
              <option value="">{t('academics.chooseTeacher')}</option>
              {teachers.data?.items.map((tch) => (
                <option key={tch.id} value={tch.id}>
                  {tch.full_name}
                </option>
              ))}
            </Select>
            <Select
              aria-label={t('students.subjects')}
              value={subjectId}
              onChange={(e) => setSubjectId(e.target.value)}
            >
              <option value="">{t('academics.anySubject')}</option>
              {cls.subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </div>
          <label className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              className="h-5 w-5"
              checked={classTeacher}
              onChange={(e) => setClassTeacher(e.target.checked)}
            />
            {t('academics.classTeacher')}
          </label>
          <Button disabled={!teacherId} busy={assign.isPending} onClick={() => assign.mutate()}>
            {t('academics.assign')}
          </Button>
        </section>
      </div>
    </Dialog>
  );
}

function SubjectsTab() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const onError = useErrorToast();
  const subjects = useSubjects();
  const form = useForm({ defaultValues: { name: '', code: '' } });
  const save = useMutation({
    mutationFn: (v: { name: string; code: string }) => api.post('/subjects', v),
    onSuccess: async () => {
      form.reset();
      await queryClient.invalidateQueries({ queryKey: ['subjects'] });
    },
    onError,
  });
  return (
    <div className="space-y-4">
      <Card>
        <form
          className="grid gap-3 sm:grid-cols-[1fr_8rem_auto] sm:items-end"
          onSubmit={form.handleSubmit((v) => save.mutate(v))}
        >
          <Field label={t('academics.subjectName')}>
            {(id) => <Input id={id} {...form.register('name', { required: true })} />}
          </Field>
          <Field label={t('academics.subjectCode')}>
            {(id) => (
              <Input id={id} maxLength={20} {...form.register('code', { required: true })} />
            )}
          </Field>
          <Button type="submit" busy={save.isPending}>
            {t('common.add')}
          </Button>
        </form>
      </Card>
      {subjects.isPending && <Skeleton lines={2} />}
      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
        {subjects.data?.map((s) => (
          <li key={s.id} className="flex min-h-12 items-center justify-between px-4">
            <span className="font-medium">{s.name}</span>
            <Badge>{s.code}</Badge>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AcademicsPage() {
  const { t } = useTranslation();
  const classes = useClasses();
  const [adding, setAdding] = useState(false);
  const [openClass, setOpenClass] = useState<SchoolClass | null>(null);

  return (
    <section>
      <PageHeader title={t('more.academics')} />
      <Tabs.Root defaultValue="classes">
        <Tabs.List className="mb-4 grid grid-cols-2 rounded-xl bg-slate-200 p-1">
          {(['classes', 'subjects'] as const).map((v) => (
            <Tabs.Trigger
              key={v}
              value={v}
              className="min-h-11 rounded-lg text-sm font-semibold text-slate-700 data-[state=active]:bg-white data-[state=active]:text-indigo-800 data-[state=active]:shadow"
            >
              {t(`academics.${v}`)}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="classes" className="space-y-3">
          <Button onClick={() => setAdding(true)}>{t('academics.addClass')}</Button>
          {classes.isPending && <Skeleton />}
          {classes.data?.length === 0 && <EmptyState title={t('academics.noClasses')} />}
          <ul className="space-y-2">
            {classes.data?.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className="block w-full text-left"
                  onClick={() => setOpenClass(c)}
                >
                  <Card className="hover:border-indigo-300">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-lg font-semibold">{c.label}</p>
                      <span className="text-sm text-slate-600">
                        {t('academics.studentCount', { count: c.student_count })}
                      </span>
                    </div>
                    <p className="text-sm text-slate-600">
                      {c.subjects.length
                        ? c.subjects.map((s) => s.name).join(', ')
                        : t('academics.noSubjectsYet')}
                    </p>
                  </Card>
                </button>
              </li>
            ))}
          </ul>
        </Tabs.Content>
        <Tabs.Content value="subjects">
          <SubjectsTab />
        </Tabs.Content>
      </Tabs.Root>
      <AddClassDialog open={adding} onOpenChange={setAdding} />
      {openClass && (
        <ClassDialog
          cls={classes.data?.find((c) => c.id === openClass.id) ?? openClass}
          onClose={() => setOpenClass(null)}
        />
      )}
    </section>
  );
}
