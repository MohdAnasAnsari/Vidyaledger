import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Badge, Card } from '../../components/ui';
import { api } from '../../lib/api';
import { useFeature } from '../auth/useAuth';

interface Today {
  date: string;
  off_reason: string | null;
  classes: { class_id: string; label: string; students: number; marked: number }[];
}

/** Teacher home: which of my classes still need today's attendance. */
export function TodayClassesCard() {
  const { t } = useTranslation();
  const enabled = useFeature('attendance_students');
  const today = useQuery({
    queryKey: ['attendance-today'],
    queryFn: ({ signal }) => api.get<Today>('/attendance/students/today', undefined, signal),
    enabled,
  });
  if (!enabled || !today.data || today.data.classes.length === 0) return null;
  return (
    <Card>
      <p className="text-sm text-slate-600">{t('attendance.todayClasses')}</p>
      {today.data.off_reason && <p className="text-sm text-slate-700">{today.data.off_reason}</p>}
      <ul className="mt-1 divide-y divide-slate-100">
        {today.data.classes.map((c) => {
          const done = c.students > 0 && c.marked >= c.students;
          return (
            <li key={c.class_id}>
              <Link
                to={`/attendance?class=${c.class_id}`}
                className="flex min-h-12 items-center justify-between gap-2"
              >
                <span className="font-medium">{c.label}</span>
                {done ? (
                  <Badge tone="green">{t('attendance.done')}</Badge>
                ) : (
                  <Badge tone="amber">
                    {t('attendance.pendingCount', { marked: c.marked, total: c.students })}
                  </Badge>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
