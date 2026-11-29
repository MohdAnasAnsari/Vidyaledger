import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Card, EmptyState, Input, PageHeader } from '../../components/ui';
import { api, type Page } from '../../lib/api';
import { useMe } from '../auth/useAuth';
import type { StudentListItem } from '../students/api';
import { MyFeesPage } from './StudentFeesPage';

/** HM's Fees tab: fee setup + find a student to record a payment. Students see their ledger. */
export function FeesHomePage() {
  const me = useMe();
  if (me.role === 'STUDENT') return <MyFeesPage />;
  return <HeadmasterFees />;
}

function HeadmasterFees() {
  const { t } = useTranslation();
  const [search, setSearch] = useState('');
  const results = useQuery({
    queryKey: ['students', 'fee-search', search],
    queryFn: ({ signal }) =>
      api.get<Page<StudentListItem>>('/students', { search, status: 'ACTIVE', limit: 20 }, signal),
    enabled: search.trim().length >= 2,
    placeholderData: keepPreviousData,
  });

  return (
    <section className="space-y-4">
      <PageHeader title={t('nav.fees')} />
      <Link to="/fees/setup" className="block">
        <Card className="hover:border-indigo-300">
          <p className="font-semibold">{t('fees.setup')}</p>
          <p className="text-sm text-slate-600">{t('fees.setupHint')}</p>
        </Card>
      </Link>
      <div>
        <h2 className="mb-2 font-semibold">{t('fees.findStudent')}</h2>
        <Input
          type="search"
          aria-label={t('fees.findStudent')}
          placeholder={t('students.searchPlaceholder')}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {search.trim().length >= 2 && results.data?.items.length === 0 && (
        <EmptyState title={t('students.empty')} />
      )}
      <ul className="space-y-2">
        {results.data?.items.map((s) => (
          <li key={s.id}>
            <Link to={`/students/${s.id}/fees`} className="block">
              <Card className="hover:border-indigo-300">
                <p className="font-semibold">{s.full_name}</p>
                <p className="text-sm text-slate-600">
                  {s.class_label} · {t('students.fatherShort')} {s.father_name}
                </p>
              </Card>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
