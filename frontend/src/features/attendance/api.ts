export type AttendanceStatus = 'PRESENT' | 'ABSENT' | 'LEAVE' | 'HALF_DAY';

export interface RosterRow {
  student_id: string;
  full_name: string;
  roll_no: number | null;
  status: AttendanceStatus | null;
}

export interface Roster {
  class_id: string;
  date: string;
  off_reason: string | null;
  editable: boolean;
  rows: RosterRow[];
}

export interface Summary {
  working_days: number;
  present: number;
  absent: number;
  leave: number;
  half_day: number;
  not_marked: number;
  percentage: number | null;
}

export interface StudentReport {
  student_id: string;
  month: string;
  days: { date: string; status: AttendanceStatus | null; off: string | null; in_range: boolean }[];
  summary: Summary;
}

export interface TeacherDay {
  id: string;
  date: string;
  status: AttendanceStatus;
  check_in_at: string | null;
  source: 'SELF' | 'HEADMASTER';
  note: string | null;
}

export interface TeacherMonth {
  teacher_id: string;
  teacher_name: string;
  days: {
    date: string;
    status: AttendanceStatus | null;
    source: 'SELF' | 'HEADMASTER' | null;
    check_in_at: string | null;
    note: string | null;
    off: string | null;
  }[];
  summary: Summary;
}

export const STATUSES: AttendanceStatus[] = ['PRESENT', 'ABSENT', 'LEAVE', 'HALF_DAY'];

export const statusStyle: Record<AttendanceStatus, string> = {
  PRESENT: 'bg-emerald-600 text-white',
  ABSENT: 'bg-red-600 text-white',
  LEAVE: 'bg-amber-500 text-white',
  HALF_DAY: 'bg-indigo-600 text-white',
};

export const cellStyle: Record<AttendanceStatus, string> = {
  PRESENT: 'bg-emerald-100 text-emerald-900',
  ABSENT: 'bg-red-100 text-red-900',
  LEAVE: 'bg-amber-100 text-amber-900',
  HALF_DAY: 'bg-indigo-100 text-indigo-900',
};

export function shiftMonth(month: string, delta: number): string {
  const [y = 2026, m = 1] = month.split('-').map(Number);
  const d = new Date(Date.UTC(y, m - 1 + delta, 1));
  return d.toISOString().slice(0, 7);
}
