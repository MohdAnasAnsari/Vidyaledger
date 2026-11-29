import { useQuery } from '@tanstack/react-query';
import { api } from '../../lib/api';

export type DueStatus = 'DUE' | 'PARTIAL' | 'PAID' | 'WAIVED' | 'VOID';

export interface Due {
  id: string;
  month: string;
  computed_amount_paise: number;
  final_amount_paise: number;
  paid_amount_paise: number;
  outstanding_paise: number;
  status: DueStatus;
  override_reason: string | null;
  overridden_at: string | null;
  lines: { description: string; amount_paise: number }[];
}

export interface Ledger {
  student_id: string;
  dues: Due[];
  total_pending_paise: number;
  credit_paise: number;
  missing_months: string[];
}

export interface InvoiceBrief {
  id: string;
  invoice_no: string;
  status: 'ISSUED' | 'VOID';
  pdf_ready: boolean;
}

export interface Payment {
  id: string;
  student_id: string;
  amount_paise: number;
  mode: 'CASH' | 'UPI' | 'ONLINE' | 'OTHER';
  paid_on: string;
  reference: string | null;
  note: string | null;
  status: 'ACTIVE' | 'VOID';
  recorded_by_name: string | null;
  created_at: string;
  void_reason: string | null;
  voided_at: string | null;
  allocations: { month: string; amount_paise: number; source: 'DIRECT' | 'CREDIT' }[];
  unallocated_paise: number;
  invoice: InvoiceBrief | null;
}

export interface FeeItem {
  id: string;
  class_id: string;
  scope: 'CLASS' | 'SUBJECT';
  subject_id: string | null;
  name: string;
  monthly_amount_paise: number;
  effective_from_month: string;
  effective_to_month: string | null;
  is_active: boolean;
}

export function useLedger(studentId: string | null | undefined) {
  return useQuery({
    queryKey: ['ledger', studentId],
    queryFn: ({ signal }) =>
      api.get<Ledger>(`/students/${studentId ?? ''}/dues`, undefined, signal),
    enabled: Boolean(studentId),
  });
}

export function usePayments(studentId: string | null | undefined) {
  return useQuery({
    queryKey: ['payments', studentId],
    queryFn: ({ signal }) =>
      api.get<Payment[]>(`/students/${studentId ?? ''}/payments`, undefined, signal),
    enabled: Boolean(studentId),
  });
}

export function useFeeItems(classId: string, includeClosed: boolean) {
  return useQuery({
    queryKey: ['fee-items', classId, includeClosed],
    queryFn: ({ signal }) =>
      api.get<FeeItem[]>(
        '/fee-items',
        { class_id: classId, include_closed: includeClosed },
        signal,
      ),
    enabled: Boolean(classId),
  });
}
