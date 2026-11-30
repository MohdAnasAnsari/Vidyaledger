import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { Card, EmptyState, Input, PageHeader } from '../../components/ui';
import { api, type Page } from '../../lib/api';
import { useFeature, useMe } from '../auth/useAuth';
import { ClassFeesView } from '../reports/ClassFeesView';
import type { StudentListItem } from '../students/api';
import { MyFeesPage } from './StudentFeesPage';

/** HM's Fees tab: the class fee view, shortcuts and student search. Students see their ledger. */
export function FeesHomePage() {
  const me = useMe();
  if (me.role === 'STUDENT') return <MyFeesPage />;
  return <HeadmasterFees />;
}

function HeadmasterFees() {
  const { t } = useTranslation();
  const claimsOn = useFeature('upi_pay_link');
  const [search, setSearch] = useState('');
  const results = useQuery({
    queryKey: ['students', 'fee-search', search],
    queryFn: ({ signal }) =>
      api.get<Page<StudentListItem>>('/students', { search, status: 'ACTIVE', limit: 20 }, signal),
    enabled: search.trim().length >= 2,
    placeholderData: keepPreviousData,
  });
  const searching = search.trim().length >= 2;

  return (
    <section className="space-y-4">
      <PageHeader title={t('nav.fees')} />
      <nav aria-label={t('fees.shortcuts')} className="flex gap-2 overflow-x-auto pb-1">
        {[
          { to: '/fees/setup', label: t('fees.setup') },
          { to: '/defaulters', label: t('defaulters.title') },
          ...(claimsOn ? [{ to: '/payment-claims', label: t('upi.claims') }] : []),
        ].map((link) => (
          <Link
            key={link.to}
            to={link.to}
            className="inline-flex min-h-11 shrink-0 items-center rounded-full bg-white px-4 text-sm font-medium text-indigo-700 ring-1 ring-slate-300"
          >
            {link.label}
          </Link>
        ))}
      </nav>
      <Input
        type="search"
        aria-label={t('fees.findStudent')}
        placeholder={t('fees.findStudent')}
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      {searching ? (
        <>
          {results.data?.items.length === 0 && <EmptyState title={t('students.empty')} />}
          <ul className="space-y-2">
            {results.data?.items.map((s) => (
              <li key={s.id}>
                <Link to={`/students/${s.id}?tab=fees`} className="block">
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
        </>
      ) : (
        <section aria-labelledby="class-fees-heading" className="space-y-3 pt-2">
          <div>
            <h2 id="class-fees-heading" className="text-lg font-semibold">
              {t('classFees.sectionTitle')}
            </h2>
            <p className="text-sm text-slate-600">{t('classFees.sectionHint')}</p>
          </div>
          <ClassFeesView />
        </section>
      )}
    </section>
  );
}
