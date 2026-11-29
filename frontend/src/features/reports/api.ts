export type FeeViewStatus = 'PAID' | 'PARTIAL' | 'DUE' | 'WAIVED' | 'NONE';

export interface Dashboard {
  month: string;
  fees: {
    billed_paise: number;
    collected_paise: number;
    pending_paise: number;
    received_paise: number;
    outstanding_paise: number;
  };
  defaulters: number;
  defaulter_months: number;
  attendance_today: {
    off_reason: string | null;
    active_students: number;
    marked: number;
    present: number;
    absent: number;
    leave: number;
    half_day: number;
    percentage: number | null;
    classes_marked: number;
    classes_total: number;
  } | null;
  teachers_today: { marked: number; total: number } | null;
  pending_claims: number | null;
}

export interface ClassFeeRow {
  student_id: string;
  full_name: string;
  roll_no: number | null;
  father_name: string;
  student_status: 'ACTIVE' | 'LEFT' | 'PENDING';
  status: FeeViewStatus;
  amount_paise: number;
  paid_paise: number;
  balance_paise: number;
  total_pending_paise: number;
  added_by_name: string | null;
}

export interface ClassFees {
  class_id: string;
  class_label: string;
  month: string;
  items: ClassFeeRow[];
  page: number;
  limit: number;
  total: number;
  summary: {
    students: number;
    counts: Partial<Record<FeeViewStatus, number>>;
    billed_paise: number;
    paid_paise: number;
    balance_paise: number;
  };
  added_by_options: { id: string; name: string }[];
}

export interface Defaulter {
  student_id: string;
  full_name: string;
  roll_no: number | null;
  class_label: string;
  father_name: string;
  father_phone: string;
  student_status: 'ACTIVE' | 'LEFT' | 'PENDING';
  oldest_month: string;
  open_months: number;
  pending_paise: number;
}

export interface Defaulters {
  items: Defaulter[];
  page: number;
  limit: number;
  total: number;
  total_pending_paise: number;
  older_than_months: number;
}
