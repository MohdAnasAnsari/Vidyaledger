import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { BackButton } from '../../components/BackButton';
import { Card } from '../../components/ui';
import { api } from '../../lib/api';
import { useAuth, useMe } from './useAuth';

/** Sibling picker (brief §7): one login, several children. */
export function SelectStudentPage() {
  const { t } = useTranslation();
  const me = useMe();
  const { selectStudent, studentId } = useAuth();
  const navigate = useNavigate();

  const pick = async (id: string) => {
    await api.post('/auth/select-student', { student_id: id });
    selectStudent(id);
    void navigate('/', { replace: true });
  };

  return (
    <div className="mx-auto max-w-md px-4 pt-[calc(2rem+env(safe-area-inset-top))] pb-8">
      {studentId && <BackButton fallback="/more" />}
      <h1 className="mb-1 text-xl font-bold">{t('select.title')}</h1>
      <p className="mb-4 text-slate-700">{t('select.intro')}</p>
      <ul className="space-y-3">
        {me.students.map((s) => (
          <li key={s.id}>
            <button
              type="button"
              className="block w-full text-left"
              onClick={() => void pick(s.id)}
            >
              <Card className="hover:border-indigo-300">
                <p className="text-lg font-semibold">{s.full_name}</p>
                <p className="text-slate-600">
                  {s.class_label}
                  {s.roll_no !== null && ` · ${t('students.rollShort')} ${String(s.roll_no)}`}
                </p>
              </Card>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
