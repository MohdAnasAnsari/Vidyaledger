import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { fetchReadiness } from './api';

// Render's free tier can take about a minute to wake up. 8 retries with capped
// exponential backoff (1, 2, 4, 8, 15, 15, 15, 15 s) wait roughly 75 s before giving up.
const MAX_RETRIES = 8;
const retryDelay = (attempt: number) => Math.min(1000 * 2 ** attempt, 15_000);

type Tone = 'pending' | 'ok' | 'error';

const toneClasses: Record<Tone, string> = {
  pending: 'border-amber-300 bg-amber-50 text-amber-900',
  ok: 'border-emerald-300 bg-emerald-50 text-emerald-900',
  error: 'border-red-300 bg-red-50 text-red-900',
};

function StatusCard({
  tone,
  compact,
  children,
}: {
  tone: Tone;
  compact: boolean;
  children: ReactNode;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border ${
        compact ? 'px-3 py-2 text-sm' : 'min-h-11 px-4 py-3'
      } ${toneClasses[tone]}`}
    >
      {children}
    </div>
  );
}

/** Pings readiness so a cold-starting server shows "waking up" instead of a blank screen. */
export function ServerStatus({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => fetchReadiness(signal),
    retry: MAX_RETRIES,
    retryDelay,
    staleTime: 30_000,
  });

  if (health.isSuccess) {
    return (
      <StatusCard tone="ok" compact={compact}>
        <span>{t('server.connected')}</span>
      </StatusCard>
    );
  }

  if (health.isError) {
    return (
      <StatusCard tone="error" compact={compact}>
        <span>{t('server.unreachable')}</span>
        <button
          type="button"
          onClick={() => void health.refetch()}
          className="min-h-11 rounded-lg bg-red-700 px-4 font-medium text-white hover:bg-red-800"
        >
          {t('server.retry')}
        </button>
      </StatusCard>
    );
  }

  return (
    <StatusCard tone="pending" compact={compact}>
      <span>{health.failureCount > 0 ? t('server.waking') : t('server.connecting')}</span>
    </StatusCard>
  );
}
