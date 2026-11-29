import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router';
import { ConfirmDialog, Dialog } from '../../components/Dialog';
import { useToast } from '../../components/toast';
import {
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Skeleton,
  Textarea,
} from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { formatDate, formatDateTime } from '../../lib/format';
import { useAuth, useMe } from '../auth/useAuth';
import { formatBytes, type Notice } from './api';
import { TypeBadge } from './NoticesPage';

function FileButtons({ notice }: { notice: Notice }) {
  const { t } = useTranslation();
  const toast = useToast();
  const open = async (download: boolean) => {
    const tab = download ? null : window.open('', '_blank');
    try {
      const link = await api.get<{ url: string; file_name: string }>(
        `/notices/${notice.id}/file-link`,
        { download },
      );
      if (tab) tab.location.href = link.url;
      else window.location.href = link.url;
    } catch (e) {
      tab?.close();
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
    }
  };
  return (
    <Card>
      <p className="font-medium">
        📎 {notice.file_name}{' '}
        <span className="text-sm text-slate-500">{formatBytes(notice.file_size)}</span>
      </p>
      <div className="mt-2 flex gap-2">
        <Button variant="secondary" onClick={() => void open(false)}>
          {t('notices.openFile')}
        </Button>
        <Button variant="secondary" onClick={() => void open(true)}>
          {t('fees.download')}
        </Button>
      </div>
    </Card>
  );
}

function EditDialog({ notice, onClose }: { notice: Notice; onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [title, setTitle] = useState(notice.title);
  const [body, setBody] = useState(notice.body);
  const [again, setAgain] = useState(false);
  const save = useMutation({
    mutationFn: () => api.patch(`/notices/${notice.id}`, { title, body, notify_again: again }),
    onSuccess: async () => {
      toast.show(t('common.saved'));
      await queryClient.invalidateQueries({ queryKey: ['notice', notice.id] });
      await queryClient.invalidateQueries({ queryKey: ['notices'] });
      onClose();
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t('common.edit')}>
      <div className="space-y-3">
        <Field label={t('notices.titleLabel')}>
          {(id) => <Input id={id} value={title} onChange={(e) => setTitle(e.target.value)} />}
        </Field>
        <Field label={t('notices.body')}>
          {(id) => (
            <Textarea id={id} rows={5} value={body} onChange={(e) => setBody(e.target.value)} />
          )}
        </Field>
        <label className="flex min-h-11 items-center gap-2">
          <input
            type="checkbox"
            className="h-5 w-5"
            checked={again}
            onChange={(e) => setAgain(e.target.checked)}
          />
          {t('notices.notifyAgain')}
        </label>
        <Button block busy={save.isPending} onClick={() => save.mutate()}>
          {t('common.save')}
        </Button>
      </div>
    </Dialog>
  );
}

export function NoticeDetailPage() {
  const { t } = useTranslation();
  const { id = '' } = useParams();
  const me = useMe();
  const { studentId } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const isStudent = me.role === 'STUDENT';
  const notice = useQuery({
    queryKey: ['notice', id],
    queryFn: ({ signal }) => api.get<Notice>(`/notices/${id}`, undefined, signal),
  });

  // Opening marks it read for the selected child (brief §8.9).
  useEffect(() => {
    if (!isStudent || !notice.data) return;
    void api
      .post(`/notices/${id}/read`, { student_id: studentId ?? notice.data.student_id })
      .then(() => queryClient.invalidateQueries({ queryKey: ['notices'] }))
      .catch(() => undefined);
  }, [isStudent, notice.data, id, studentId, queryClient]);

  const remove = useMutation({
    mutationFn: () => api.del(`/notices/${id}`),
    onSuccess: async () => {
      toast.show(t('notices.deleted'));
      await queryClient.invalidateQueries({ queryKey: ['notices'] });
      void navigate('/notices', { replace: true });
    },
  });

  if (notice.isPending) return <Skeleton lines={4} />;
  if (notice.isError)
    return <ErrorBanner message={t('common.loadFailed')} onRetry={() => void notice.refetch()} />;
  const n = notice.data;

  return (
    <article className="space-y-4">
      <PageHeader title={n.title} action={<TypeBadge type={n.type} />} />
      <p className="text-sm text-slate-600">
        {n.author_name} · {formatDateTime(n.created_at)}
      </p>
      {n.due_date && (
        <p className="font-medium text-amber-800">
          {t('notices.due', { date: formatDate(n.due_date) })}
        </p>
      )}
      {n.body && (
        <Card>
          <p className="whitespace-pre-wrap text-slate-900">{n.body}</p>
        </Card>
      )}
      {n.link_url && (
        <a
          href={n.link_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center break-all font-medium text-indigo-700 underline"
        >
          {n.link_url}
        </a>
      )}
      {n.has_file && <FileButtons notice={n} />}
      {!isStudent && (
        <Card>
          <p className="text-sm text-slate-700">
            {t('notices.sentTo', { targets: n.targets.join(', ') })}
          </p>
          <p className="font-semibold">
            {t('notices.readCount', { read: n.read_count, total: n.recipient_count })}
          </p>
          <div className="mt-3 flex gap-2">
            <Button variant="secondary" onClick={() => setEditing(true)}>
              {t('common.edit')}
            </Button>
            <Button variant="ghost" className="text-red-700" onClick={() => setDeleting(true)}>
              {t('notices.delete')}
            </Button>
          </div>
        </Card>
      )}
      {editing && <EditDialog notice={n} onClose={() => setEditing(false)} />}
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={t('notices.delete')}
        confirmLabel={t('notices.delete')}
        danger
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
      >
        {t('notices.deleteConfirm')}
      </ConfirmDialog>
    </article>
  );
}
