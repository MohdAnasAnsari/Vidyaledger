import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Input,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { api, type Page } from '../../lib/api';
import { useClasses } from '../academics/api';
import { useMe } from '../auth/useAuth';
import type { StudentListItem, StudentStatus } from './api';

export function StatusBadge({ status }: { status: StudentStatus }) {
  const { t } = useTranslation();
  const tone = status === 'ACTIVE' ? 'green' : status === 'PENDING' ? 'amber' : 'slate';
  return <Badge tone={tone}>{t(`students.status.${status}`)}</Badge>;
}

export function StudentsPage() {
  const { t } = useTranslation();
  const me = useMe();
  const classes = useClasses();
  const [classId, setClassId] = useState('');
  const [status, setStatus] = useState<'' | StudentStatus>('ACTIVE');
  const [search, setSearch] = useState('');
  const [mineOnly, setMineOnly] = useState(false);
  const [page, setPage] = useState(1);

  const list = useQuery({
    queryKey: ['students', classId, status, search, mineOnly, page],
    queryFn: ({ signal }) =>
      api.get<Page<StudentListItem>>(
        '/students',
        {
          class_id: classId,
          status,
          search,
          added_by: mineOnly ? me.id : undefined,
          page,
          limit: 50,
        },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
  const data = list.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const reset = () => setPage(1);

  return (
    <section>
      <PageHeader
        title={t('nav.students')}
        action={
          <Link
            to="/students/new"
            className="inline-flex min-h-11 items-center rounded-lg bg-indigo-700 px-4 font-medium text-white hover:bg-indigo-800"
          >
            {t('students.add')}
          </Link>
        }
      />
      <div className="mb-4 grid gap-2 sm:grid-cols-3">
        <Select
          aria-label={t('students.class')}
          value={classId}
          onChange={(e) => {
            setClassId(e.target.value);
            reset();
          }}
        >
          <option value="">{t('students.allClasses')}</option>
          {classes.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </Select>
        <Select
          aria-label={t('students.statusLabel')}
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as '' | StudentStatus);
            reset();
          }}
        >
          <option value="">{t('common.all')}</option>
          {(['ACTIVE', 'PENDING', 'LEFT'] as const).map((s) => (
            <option key={s} value={s}>
              {t(`students.status.${s}`)}
            </option>
          ))}
        </Select>
        <Input
          type="search"
          aria-label={t('common.search')}
          placeholder={t('students.searchPlaceholder')}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            reset();
          }}
        />
      </div>
      <label className="mb-4 flex min-h-11 items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="h-5 w-5"
          checked={mineOnly}
          onChange={(e) => {
            setMineOnly(e.target.checked);
            reset();
          }}
        />
        {t('students.addedByMe')}
      </label>

      {list.isPending && <Skeleton />}
      {list.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void list.refetch()} />
      )}
      {data?.items.length === 0 && <EmptyState title={t('students.empty')} />}
      <ul className="space-y-2">
        {data?.items.map((s) => (
          <li key={s.id}>
            <Link to={`/students/${s.id}`} className="block">
              <Card className="hover:border-indigo-300">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-semibold">
                      {s.roll_no !== null && <span className="text-slate-500">#{s.roll_no} </span>}
                      {s.full_name}
                    </p>
                    <p className="text-sm text-slate-600">
                      {s.class_label} · {t('students.fatherShort')} {s.father_name}
                    </p>
                    {s.created_by_name && (
                      <p className="text-xs text-slate-500">
                        {t('students.addedBy')}: {s.created_by_name}
                        {s.source === 'GOOGLE_FORM' ? ` · ${t('students.viaForm')}` : ''}
                      </p>
                    )}
                  </div>
                  <StatusBadge status={s.status} />
                </div>
              </Card>
            </Link>
          </li>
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
    </section>
  );
}
