import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ConfirmDialog, Dialog } from '../../components/Dialog';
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
import { ApiError, api } from '../../lib/api';
import { currentMonthIST, formatINR, formatMonth, parseRupeesToPaise } from '../../lib/format';
import { useClasses, type SchoolClass } from '../academics/api';
import { useFeeItems, type FeeItem } from './api';

function nextMonth(): string {
  const [y = 2026, m = 1] = currentMonthIST().split('-').map(Number);
  const d = new Date(Date.UTC(y, m, 1));
  return d.toISOString().slice(0, 7);
}

function ItemDialog({
  cls,
  replacing,
  onClose,
}: {
  cls: SchoolClass;
  replacing: FeeItem | null;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<'CLASS' | 'SUBJECT'>(
    replacing?.scope ?? (cls.subjects.length > 0 ? 'SUBJECT' : 'CLASS'),
  );
  const [subjectId, setSubjectId] = useState(replacing?.subject_id ?? cls.subjects[0]?.id ?? '');
  const [name, setName] = useState(replacing?.name ?? '');
  const [amount, setAmount] = useState(
    replacing ? String(replacing.monthly_amount_paise / 100) : '',
  );
  const [from, setFrom] = useState(replacing ? nextMonth() : currentMonthIST());
  const [error, setError] = useState<string | null>(null);
  const paise = parseRupeesToPaise(amount);
  const save = useMutation({
    onMutate: () => setError(null),
    mutationFn: () =>
      api.post('/fee-items', {
        class_id: cls.id,
        scope,
        subject_id: scope === 'SUBJECT' ? subjectId : null,
        name: name.trim() || null,
        monthly_amount_paise: paise,
        effective_from_month: `${from}-01`,
        replaces_id: replacing?.id ?? null,
      }),
    onSuccess: async () => {
      toast.show(t('common.saved'));
      await queryClient.invalidateQueries({ queryKey: ['fee-items'] });
      onClose();
    },
    // Shown inside the sheet, next to the fields it is about.
    onError: (e) => setError(e instanceof ApiError ? e.message : t('common.unexpectedError')),
  });

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={
        replacing ? t('feeSetup.changeAmount', { name: replacing.name }) : t('feeSetup.addItem')
      }
      description={replacing ? t('feeSetup.changeHint') : undefined}
    >
      <div className="space-y-3">
        {!replacing && (
          <>
            <Field label={t('feeSetup.appliesTo')}>
              {(id) => (
                <Select
                  id={id}
                  value={scope}
                  onChange={(e) => setScope(e.target.value as 'CLASS' | 'SUBJECT')}
                >
                  <option value="SUBJECT">{t('feeSetup.scopeSubject')}</option>
                  <option value="CLASS">{t('feeSetup.scopeClass')}</option>
                </Select>
              )}
            </Field>
            {scope === 'SUBJECT' ? (
              <Field label={t('students.subjects')}>
                {(id) => (
                  <Select id={id} value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
                    {cls.subjects.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            ) : (
              <Field label={t('feeSetup.name')} hint={t('feeSetup.nameHint')}>
                {(id, d) => (
                  <Input
                    id={id}
                    aria-describedby={d}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                )}
              </Field>
            )}
          </>
        )}
        <Field label={t('feeSetup.monthlyAmount')}>
          {(id) => (
            <Input
              id={id}
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          )}
        </Field>
        <Field label={t('feeSetup.from')}>
          {(id) => (
            <Input id={id} type="month" value={from} onChange={(e) => setFrom(e.target.value)} />
          )}
        </Field>
        {error && (
          <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
            {error}
          </p>
        )}
        <Button
          block
          disabled={paise === null || (scope === 'SUBJECT' && !subjectId)}
          busy={save.isPending}
          onClick={() => save.mutate()}
        >
          {t('common.save')}
        </Button>
      </div>
    </Dialog>
  );
}

export function FeeSetupPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const classes = useClasses();
  const [classId, setClassId] = useState('');
  const [showClosed, setShowClosed] = useState(false);
  const [dialog, setDialog] = useState<{ replacing: FeeItem | null } | null>(null);
  const [closing, setClosing] = useState<FeeItem | null>(null);
  const cls = classes.data?.find((c) => c.id === classId) ?? classes.data?.[0];
  const items = useFeeItems(cls?.id ?? '', showClosed);

  const close = useMutation({
    mutationFn: (item: FeeItem) =>
      api.post(`/fee-items/${item.id}/close`, { effective_to_month: `${currentMonthIST()}-01` }),
    onSuccess: async () => {
      setClosing(null);
      toast.show(t('common.saved'));
      await queryClient.invalidateQueries({ queryKey: ['fee-items'] });
    },
    onError: (e) =>
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error'),
  });

  const total = (items.data ?? [])
    .filter((i) => i.effective_to_month === null)
    .reduce((sum, i) => sum + i.monthly_amount_paise, 0);

  return (
    <section className="space-y-4">
      <PageHeader title={t('fees.setup')} />
      {classes.isPending && <Skeleton lines={2} />}
      {classes.data?.length === 0 && <EmptyState title={t('academics.noClasses')} />}
      {cls && (
        <>
          <Select
            aria-label={t('students.class')}
            value={cls.id}
            onChange={(e) => setClassId(e.target.value)}
          >
            {classes.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </Select>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button onClick={() => setDialog({ replacing: null })}>{t('feeSetup.addItem')}</Button>
            <label className="flex min-h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="h-5 w-5"
                checked={showClosed}
                onChange={(e) => setShowClosed(e.target.checked)}
              />
              {t('feeSetup.showEnded')}
            </label>
          </div>
          {items.isPending && <Skeleton />}
          {items.data?.length === 0 && <EmptyState title={t('feeSetup.empty')} />}
          <ul className="space-y-2">
            {items.data?.map((item) => (
              <Card as="li" key={item.id}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold">{item.name}</p>
                    <p className="text-sm text-slate-600">
                      {item.scope === 'CLASS'
                        ? t('feeSetup.everyone')
                        : t('feeSetup.subjectStudents')}{' '}
                      · {t('feeSetup.since', { month: formatMonth(item.effective_from_month) })}
                      {item.effective_to_month &&
                        ` · ${t('feeSetup.until', { month: formatMonth(item.effective_to_month) })}`}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-lg font-bold">{formatINR(item.monthly_amount_paise)}</p>
                    {item.effective_to_month && <Badge>{t('feeSetup.ended')}</Badge>}
                  </div>
                </div>
                {!item.effective_to_month && (
                  <div className="mt-2 flex gap-2">
                    <Button variant="secondary" onClick={() => setDialog({ replacing: item })}>
                      {t('feeSetup.changeAmountShort')}
                    </Button>
                    <Button
                      variant="ghost"
                      className="text-red-700"
                      onClick={() => setClosing(item)}
                    >
                      {t('feeSetup.stop')}
                    </Button>
                  </div>
                )}
              </Card>
            ))}
          </ul>
          <p className="text-sm text-slate-600">
            {t('feeSetup.maxPerMonth', { amount: formatINR(total) })}
          </p>
          <p className="text-sm text-slate-600">{t('feeSetup.severalClassFees')}</p>
          {dialog && (
            <ItemDialog cls={cls} replacing={dialog.replacing} onClose={() => setDialog(null)} />
          )}
          <ConfirmDialog
            open={closing !== null}
            onOpenChange={(o) => !o && setClosing(null)}
            title={t('feeSetup.stop')}
            confirmLabel={t('feeSetup.stop')}
            danger
            busy={close.isPending}
            onConfirm={() => closing && close.mutate(closing)}
          >
            {t('feeSetup.stopConfirm', {
              name: closing?.name ?? '',
              month: formatMonth(currentMonthIST()),
            })}
          </ConfirmDialog>
        </>
      )}
    </section>
  );
}
