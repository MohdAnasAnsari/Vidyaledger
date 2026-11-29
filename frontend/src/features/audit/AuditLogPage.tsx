import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  PageHeader,
  Select,
  Skeleton,
} from '../../components/ui';
import { api, type Page } from '../../lib/api';
import { formatDateTime } from '../../lib/format';

interface AuditEntry {
  id: string;
  actor_user_id: string | null;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
}

const ENTITY_TYPES = [
  '',
  'user',
  'school_settings',
  'feature_flags',
  'academic_session',
  'student',
  'intake_submission',
  'fee_item',
  'fee_due',
  'payment',
  'invoice',
  'student_attendance',
  'teacher_attendance',
  'notice',
  'teacher_payment',
];

function show(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return JSON.stringify(value);
}

function Diff({ entry }: { entry: AuditEntry }) {
  const keys = Array.from(
    new Set([...Object.keys(entry.before ?? {}), ...Object.keys(entry.after ?? {})]),
  );
  if (keys.length === 0) return null;
  return (
    <dl className="mt-2 space-y-1 text-sm">
      {keys.map((key) => (
        <div key={key} className="break-words">
          <dt className="inline font-medium text-slate-700">{key}: </dt>
          <dd className="inline text-slate-600">
            {entry.before && key in entry.before && (
              <span className="line-through">{show(entry.before[key])}</span>
            )}
            {entry.before && key in entry.before && entry.after && ' → '}
            {entry.after && key in entry.after && <span>{show(entry.after[key])}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function AuditLogPage() {
  const { t } = useTranslation();
  const [entityType, setEntityType] = useState('');
  const [page, setPage] = useState(1);
  const logs = useQuery({
    queryKey: ['audit-logs', entityType, page],
    queryFn: ({ signal }) =>
      api.get<Page<AuditEntry>>(
        '/audit-logs',
        { entity_type: entityType, page, limit: 30 },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
  const totalPages = logs.data ? Math.max(1, Math.ceil(logs.data.total / logs.data.limit)) : 1;

  return (
    <section>
      <PageHeader title={t('more.auditLog')} />
      <div className="mb-4">
        <Select
          aria-label={t('audit.entity')}
          value={entityType}
          onChange={(e) => {
            setEntityType(e.target.value);
            setPage(1);
          }}
        >
          {ENTITY_TYPES.map((type) => (
            <option key={type} value={type}>
              {type === '' ? t('audit.allEntities') : type}
            </option>
          ))}
        </Select>
      </div>
      {logs.isPending && <Skeleton />}
      {logs.isError && (
        <ErrorBanner message={t('common.loadFailed')} onRetry={() => void logs.refetch()} />
      )}
      {logs.data?.items.length === 0 && <EmptyState title={t('audit.empty')} />}
      <ul className="space-y-3">
        {logs.data?.items.map((entry) => (
          <Card as="li" key={entry.id}>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={entry.action === 'VOID' || entry.action === 'DELETE' ? 'red' : 'indigo'}>
                {entry.action}
              </Badge>
              <span className="font-medium">{entry.entity_type}</span>
              <span className="text-sm text-slate-600">
                {t(`roles.${entry.actor_role}`, entry.actor_role)}
              </span>
            </div>
            <p className="text-xs text-slate-500">{formatDateTime(entry.created_at)}</p>
            <Diff entry={entry} />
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
    </section>
  );
}
