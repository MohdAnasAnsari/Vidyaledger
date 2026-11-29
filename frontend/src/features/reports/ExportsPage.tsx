import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useToast } from '../../components/toast';
import { Button, Card, Field, Input, PageHeader, Select } from '../../components/ui';
import { ApiError, type Query } from '../../lib/api';
import { downloadFile } from '../../lib/download';
import { currentMonthIST, todayIST } from '../../lib/format';
import { useClasses } from '../academics/api';
import { useFeature } from '../auth/useAuth';

/** HM: CSV files for Excel / Google Sheets (brief §8.12). */
export function ExportsPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const classes = useClasses();
  const attendanceOn = useFeature('attendance_students');
  const [busy, setBusy] = useState<string | null>(null);
  const [studentStatus, setStudentStatus] = useState('ACTIVE');
  const [from, setFrom] = useState(`${currentMonthIST()}-01`);
  const [to, setTo] = useState(todayIST());
  const [month, setMonth] = useState(currentMonthIST());
  const [classId, setClassId] = useState('');

  const run = async (key: string, path: string, filename: string, query: Query) => {
    setBusy(key);
    try {
      await downloadFile(path, filename, query);
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : t('common.unexpectedError'), 'error');
    } finally {
      setBusy(null);
    }
  };

  const classSelect = (
    <Field label={t('students.class')}>
      {(id) => (
        <Select id={id} value={classId} onChange={(e) => setClassId(e.target.value)}>
          <option value="">{t('defaulters.allClasses')}</option>
          {classes.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );

  return (
    <section className="space-y-4">
      <PageHeader title={t('reports.exports')} />
      <p className="text-sm text-slate-600">{t('reports.exportsHint')}</p>

      <Card className="space-y-3">
        <h2 className="font-semibold">{t('reports.studentsCsv')}</h2>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t('reports.studentStatus')}>
            {(id) => (
              <Select
                id={id}
                value={studentStatus}
                onChange={(e) => setStudentStatus(e.target.value)}
              >
                <option value="ACTIVE">{t('students.status.ACTIVE')}</option>
                <option value="LEFT">{t('students.status.LEFT')}</option>
                <option value="PENDING">{t('students.status.PENDING')}</option>
                <option value="">{t('reports.allStatuses')}</option>
              </Select>
            )}
          </Field>
          {classSelect}
        </div>
        <Button
          block
          variant="secondary"
          busy={busy === 'students'}
          onClick={() =>
            void run('students', '/exports/students.csv', `students-${todayIST()}.csv`, {
              status: studentStatus || undefined,
              class_id: classId || undefined,
            })
          }
        >
          {t('reports.download')}
        </Button>
      </Card>

      <Card className="space-y-3">
        <h2 className="font-semibold">{t('reports.paymentsCsv')}</h2>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t('reports.from')}>
            {(id) => (
              <Input
                id={id}
                type="date"
                value={from}
                max={to}
                onChange={(e) => setFrom(e.target.value)}
              />
            )}
          </Field>
          <Field label={t('reports.to')}>
            {(id) => (
              <Input
                id={id}
                type="date"
                value={to}
                max={todayIST()}
                onChange={(e) => setTo(e.target.value)}
              />
            )}
          </Field>
        </div>
        <Button
          block
          variant="secondary"
          busy={busy === 'payments'}
          onClick={() =>
            void run('payments', '/exports/payments.csv', `payments-${from}-to-${to}.csv`, {
              from,
              to,
            })
          }
        >
          {t('reports.download')}
        </Button>
      </Card>

      {attendanceOn && (
        <Card className="space-y-3">
          <h2 className="font-semibold">{t('reports.attendanceCsv')}</h2>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('reports.month')}>
              {(id) => (
                <Input
                  id={id}
                  type="month"
                  value={month}
                  max={currentMonthIST()}
                  onChange={(e) => setMonth(e.target.value)}
                />
              )}
            </Field>
            {classSelect}
          </div>
          <Button
            block
            variant="secondary"
            busy={busy === 'attendance'}
            onClick={() =>
              void run('attendance', '/exports/attendance.csv', `attendance-${month}.csv`, {
                month,
                class_id: classId || undefined,
              })
            }
          >
            {t('reports.download')}
          </Button>
        </Card>
      )}
    </section>
  );
}
