import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useToast } from '../../components/toast';
import {
  Button,
  Card,
  Field,
  Input,
  Notice as Hint,
  PageHeader,
  Select,
  Textarea,
} from '../../components/ui';
import { ApiError, api, type Page } from '../../lib/api';
import { useClasses } from '../academics/api';
import { useMe } from '../auth/useAuth';
import type { StudentListItem } from '../students/api';
import type { Audience, Notice, NoticeType } from './api';

const MAX_MB = 10;
const ACCEPT = '.pdf,.jpg,.jpeg,.png,.docx,application/pdf,image/jpeg,image/png';

export function NewNoticePage() {
  const { t } = useTranslation();
  const me = useMe();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const isHM = me.role === 'HEADMASTER';
  const classes = useClasses({ mine: !isHM });
  const [type, setType] = useState<NoticeType>('ASSIGNMENT');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [link, setLink] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [audience, setAudience] = useState<Audience>('CLASS');
  const [classIds, setClassIds] = useState<Set<string>>(new Set());
  const [pickClass, setPickClass] = useState('');
  const [studentIds, setStudentIds] = useState<Set<string>>(new Set());
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const students = useQuery({
    queryKey: ['students', 'for-notice', pickClass],
    queryFn: ({ signal }) =>
      api.get<Page<StudentListItem>>(
        '/students',
        { class_id: pickClass, status: 'ACTIVE', limit: 100 },
        signal,
      ),
    enabled: audience === 'STUDENTS' && Boolean(pickClass),
  });

  const toggle = (set: Set<string>, value: string, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(value);
    else next.delete(value);
    return next;
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!title.trim()) return setError(t('notices.titleRequired'));
    if (link && !link.startsWith('https://')) return setError(t('notices.httpsOnly'));
    if (file && file.size > MAX_MB * 1024 * 1024)
      return setError(t('notices.tooBig', { mb: MAX_MB }));
    const form = new FormData();
    form.set('type', type);
    form.set('title', title.trim());
    form.set('body', body);
    form.set('audience', audience);
    if (link) form.set('link_url', link);
    if (dueDate) form.set('due_date', dueDate);
    if (audience === 'CLASS') classIds.forEach((id) => form.append('class_ids', id));
    if (audience === 'STUDENTS') studentIds.forEach((id) => form.append('student_ids', id));
    if (file) form.set('file', file);
    setBusy(true);
    try {
      const created = await api.post<Notice>('/notices', form);
      await queryClient.invalidateQueries({ queryKey: ['notices'] });
      toast.show(t('notices.sent', { count: created.recipient_count }));
      void navigate(`/notices/${created.id}`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('common.unexpectedError'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section>
      <PageHeader title={t('notices.new')} />
      <Card>
        <form noValidate className="space-y-4" onSubmit={(e) => void submit(e)}>
          <Field label={t('notices.typeLabel')}>
            {(id) => (
              <Select id={id} value={type} onChange={(e) => setType(e.target.value as NoticeType)}>
                {(['ASSIGNMENT', 'NOTICE', 'STUDY_MATERIAL'] as const).map((v) => (
                  <option key={v} value={v}>
                    {t(`notices.type.${v}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t('notices.titleLabel')}>
            {(id) => (
              <Input
                id={id}
                maxLength={160}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('notices.body')}>
            {(id) => (
              <Textarea id={id} rows={4} value={body} onChange={(e) => setBody(e.target.value)} />
            )}
          </Field>
          <Field label={t('notices.link')} hint={t('notices.linkHint')}>
            {(id, d) => (
              <Input
                id={id}
                aria-describedby={d}
                type="url"
                placeholder="https://"
                value={link}
                onChange={(e) => setLink(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('notices.dueDate')}>
            {(id) => (
              <Input
                id={id}
                type="date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('notices.fileLabel')} hint={t('notices.fileHint', { mb: MAX_MB })}>
            {(id, d) => (
              <Input
                id={id}
                aria-describedby={d}
                type="file"
                accept={ACCEPT}
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            )}
          </Field>

          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">{t('notices.sendTo')}</legend>
            <Select
              aria-label={t('notices.sendTo')}
              value={audience}
              onChange={(e) => setAudience(e.target.value as Audience)}
            >
              <option value="CLASS">{t('notices.audience.CLASS')}</option>
              <option value="STUDENTS">{t('notices.audience.STUDENTS')}</option>
              {isHM && <option value="ALL_SCHOOL">{t('notices.audience.ALL_SCHOOL')}</option>}
            </Select>
            {classes.data?.length === 0 && <Hint>{t('notices.noClasses')}</Hint>}
            {audience === 'CLASS' && (
              <div className="flex flex-wrap gap-2">
                {classes.data?.map((c) => (
                  <label
                    key={c.id}
                    className="flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-3"
                  >
                    <input
                      type="checkbox"
                      checked={classIds.has(c.id)}
                      onChange={(e) => setClassIds(toggle(classIds, c.id, e.target.checked))}
                    />
                    {c.label}
                  </label>
                ))}
              </div>
            )}
            {audience === 'STUDENTS' && (
              <>
                <Select
                  aria-label={t('students.class')}
                  value={pickClass}
                  onChange={(e) => setPickClass(e.target.value)}
                >
                  <option value="">{t('students.chooseClass')}</option>
                  {classes.data?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </Select>
                <div className="space-y-1">
                  {students.data?.items.map((s) => (
                    <label key={s.id} className="flex min-h-11 items-center gap-2">
                      <input
                        type="checkbox"
                        className="h-5 w-5"
                        checked={studentIds.has(s.id)}
                        onChange={(e) => setStudentIds(toggle(studentIds, s.id, e.target.checked))}
                      />
                      {s.full_name}
                    </label>
                  ))}
                </div>
              </>
            )}
          </fieldset>
          {error && (
            <p role="alert" className="text-red-700">
              {error}
            </p>
          )}
          <Button type="submit" block busy={busy}>
            {t('notices.send')}
          </Button>
        </form>
      </Card>
    </section>
  );
}
