import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useToast } from '../../components/toast';
import { Button, Card, EmptyState, Field, Input, PageHeader, Skeleton } from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import { formatDate, todayIST } from '../../lib/format';

interface Holiday {
  id: string;
  date: string;
  name: string;
}

export function HolidaysPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [year, setYear] = useState(Number(todayIST().slice(0, 4)));
  const [day, setDay] = useState('');
  const [name, setName] = useState('');
  const list = useQuery({
    queryKey: ['holidays', year],
    queryFn: ({ signal }) => api.get<Holiday[]>('/holidays', { year }, signal),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['holidays'] });
  const onError = (e: unknown) =>
    toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
  const add = useMutation({
    mutationFn: () => api.post('/holidays', { date: day, name }),
    onSuccess: async () => {
      setDay('');
      setName('');
      await refresh();
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/holidays/${id}`),
    onSuccess: refresh,
    onError,
  });

  return (
    <section className="space-y-4">
      <PageHeader title={t('attendance.holidays')} />
      <Card>
        <div className="grid gap-3 sm:grid-cols-[10rem_1fr_auto] sm:items-end">
          <Field label={t('attendance.date')}>
            {(id) => (
              <Input id={id} type="date" value={day} onChange={(e) => setDay(e.target.value)} />
            )}
          </Field>
          <Field label={t('attendance.holidayName')}>
            {(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Button
            disabled={!day || name.trim().length < 2}
            busy={add.isPending}
            onClick={() => add.mutate()}
          >
            {t('common.add')}
          </Button>
        </div>
      </Card>
      <div className="flex items-center justify-between">
        <Button variant="secondary" onClick={() => setYear(year - 1)}>
          ‹ {year - 1}
        </Button>
        <p className="font-semibold">{year}</p>
        <Button variant="secondary" onClick={() => setYear(year + 1)}>
          {year + 1} ›
        </Button>
      </div>
      {list.isPending && <Skeleton lines={2} />}
      {list.data?.length === 0 && <EmptyState title={t('attendance.noHolidays')} />}
      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
        {list.data?.map((h) => (
          <li key={h.id} className="flex min-h-12 items-center justify-between px-4">
            <span>
              <span className="font-medium">{formatDate(h.date)}</span> · {h.name}
            </span>
            <Button variant="ghost" className="text-red-700" onClick={() => remove.mutate(h.id)}>
              {t('academics.remove')}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
