import * as RadixDialog from '@radix-ui/react-dialog';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from './ui';

interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}

const coarsePointer = () => window.matchMedia('(pointer: coarse)').matches;

/**
 * Bottom sheet on phones, centred dialog on wider screens.
 *
 * Phones: the header (title + close) stays put while the body scrolls, and the sheet sits
 * above the on-screen keyboard (see lib/mobile.ts). It doesn't focus a field on open, so
 * the keyboard doesn't cover the form before the person has seen it.
 */
export function Dialog({ open, onOpenChange, title, description, children }: DialogProps) {
  const { t } = useTranslation();
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-slate-900/50" />
        <RadixDialog.Content
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            const content = event.currentTarget as HTMLElement;
            const first = coarsePointer()
              ? null
              : content.querySelector<HTMLElement>(
                  '[data-dialog-body] input:not([type=hidden]), [data-dialog-body] textarea, [data-dialog-body] select',
                );
            (first ?? content).focus();
          }}
          className="fixed inset-x-0 bottom-[var(--kb-inset,0px)] z-50 flex max-h-[calc(100dvh-var(--kb-inset,0px)-1rem)] flex-col rounded-t-2xl bg-white shadow-xl focus:outline-none sm:inset-x-auto sm:top-1/2 sm:bottom-auto sm:left-1/2 sm:max-h-[90dvh] sm:w-full sm:max-w-md sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-2xl"
        >
          <div className="shrink-0 border-b border-slate-100 px-5 pt-2 pb-3 sm:pt-4">
            <div
              aria-hidden="true"
              className="mx-auto mb-2 h-1.5 w-10 rounded-full bg-slate-300 sm:hidden"
            />
            <div className="flex items-start justify-between gap-3">
              <RadixDialog.Title className="pt-2 text-lg font-semibold text-slate-900">
                {title}
              </RadixDialog.Title>
              <RadixDialog.Close
                aria-label={t('common.close')}
                className="-mr-2 inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-lg text-2xl leading-none text-slate-500 hover:bg-slate-100 hover:text-slate-900"
              >
                <span aria-hidden="true">×</span>
              </RadixDialog.Close>
            </div>
            {description ? (
              <RadixDialog.Description className="mt-1 text-sm text-slate-600">
                {description}
              </RadixDialog.Description>
            ) : (
              <RadixDialog.Description className="sr-only">{title}</RadixDialog.Description>
            )}
          </div>
          <div
            data-dialog-body
            className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pt-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] [scroll-padding-bottom:1rem]"
          >
            {children}
          </div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

interface ConfirmProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  /** What exactly will happen. For money: the amount and the student (brief §11). */
  children: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  children,
  confirmLabel,
  danger = false,
  busy = false,
  onConfirm,
}: ConfirmProps) {
  const { t } = useTranslation();
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title}>
      <div className="space-y-4">
        <div className="text-slate-800">{children}</div>
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
            {t('common.cancel')}
          </Button>
          <Button variant={danger ? 'danger' : 'primary'} busy={busy} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

/** Shows a one-time PIN/password exactly once, with copy. */
export function SecretRevealDialog({
  open,
  onClose,
  title,
  secret,
  note,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  secret: string;
  note: string;
}) {
  const { t } = useTranslation();
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title={title}>
      <div className="space-y-4">
        <p
          className="rounded-xl bg-slate-100 p-4 text-center font-mono text-2xl font-bold tracking-widest text-slate-900 select-all"
          data-testid="one-time-secret"
        >
          {secret}
        </p>
        <p className="text-sm text-slate-700">{note}</p>
        <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
          <Button
            variant="secondary"
            onClick={() => void navigator.clipboard.writeText(secret).catch(() => undefined)}
          >
            {t('common.copy')}
          </Button>
          <Button onClick={onClose}>{t('common.done')}</Button>
        </div>
      </div>
    </Dialog>
  );
}
