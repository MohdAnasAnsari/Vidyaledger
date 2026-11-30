import { useTranslation } from 'react-i18next';
import { Spinner } from '../../components/ui';
import { formatCountdown, useServerWake, type ServerWake } from '../../lib/serverWake';

function Progress({ wake }: { wake: ServerWake }) {
  const { t } = useTranslation();
  const percent = Math.round(wake.progress * 100);
  return (
    <div
      role="progressbar"
      aria-label={t('server.progress')}
      aria-valuenow={percent}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-1.5 overflow-hidden rounded-full bg-amber-200"
    >
      <div
        className="h-full rounded-full bg-amber-500 transition-[width] duration-1000 ease-linear"
        style={{ width: `${String(percent)}%` }}
      />
    </div>
  );
}

/**
 * Server state for the login screen and the start-up splash. The server is pinged as soon
 * as the app opens (lib/serverWake.ts); if it is asleep, a 1:30 countdown shows here.
 */
export function ServerStatus({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  const wake = useServerWake();

  if (wake.phase === 'ready') {
    return (
      <div
        role="status"
        className={`flex items-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 text-emerald-900 ${
          compact ? 'px-3 py-2 text-sm' : 'px-4 py-3'
        }`}
      >
        <span aria-hidden="true" className="h-2 w-2 rounded-full bg-emerald-600" />
        {t('server.connected')}
      </div>
    );
  }

  if (wake.phase !== 'waking') {
    return (
      <div
        role="status"
        className={`flex items-center gap-2 rounded-xl border border-slate-200 bg-white text-slate-700 ${
          compact ? 'px-3 py-2 text-sm' : 'px-4 py-3'
        }`}
      >
        <Spinner small />
        {t('server.connecting')}
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="space-y-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-amber-950"
    >
      <div className="flex items-center justify-between gap-3">
        <p className="flex items-center gap-2 font-semibold">
          <Spinner small />
          {wake.overdue ? t('server.slowTitle') : t('server.wakingTitle')}
        </p>
        {!wake.overdue && (
          <span
            className="font-mono text-lg font-bold tabular-nums"
            aria-label={t('server.timeLeft', { time: formatCountdown(wake.secondsLeft) })}
          >
            {formatCountdown(wake.secondsLeft)}
          </span>
        )}
      </div>
      {!wake.overdue && <Progress wake={wake} />}
      <p className="text-sm">{wake.overdue ? t('server.slowText') : t('server.wakingText')}</p>
      {wake.overdue && (
        <button
          type="button"
          onClick={wake.retry}
          className="min-h-11 rounded-lg bg-amber-600 px-4 font-medium text-white hover:bg-amber-700"
        >
          {t('server.retry')}
        </button>
      )}
    </div>
  );
}

/** Slim bar under the header when the server fell asleep while the app was open. */
export function WakeBanner() {
  const { t } = useTranslation();
  const wake = useServerWake();
  if (wake.phase !== 'waking') return null;
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center justify-center gap-3 bg-amber-300 px-4 py-1.5 text-sm font-medium text-amber-950"
    >
      <span>
        {wake.overdue
          ? t('server.slowShort')
          : t('server.wakingShort', { time: formatCountdown(wake.secondsLeft) })}
      </span>
      {wake.overdue && (
        <button type="button" onClick={wake.retry} className="min-h-8 underline">
          {t('server.retry')}
        </button>
      )}
    </div>
  );
}
