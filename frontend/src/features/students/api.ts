import { useQuery } from '@tanstack/react-query';
import { api } from '../../lib/api';
import type { SubjectBrief } from '../academics/api';

export type StudentStatus = 'PENDING' | 'ACTIVE' | 'LEFT';

export interface Student {
  id: string;
  session_id: string;
  class_id: string;
  class_label: string;
  roll_no: number | null;
  full_name: string;
  father_name: string;
  student_phone: string | null;
  father_phone: string;
  address: string | null;
  dob: string | null;
  join_date: string;
  leave_date: string | null;
  status: StudentStatus;
  source: 'APP' | 'GOOGLE_FORM';
  consent_given_at: string | null;
  created_by: string | null;
  created_by_name: string | null;
  approved_at: string | null;
  subjects: SubjectBrief[];
}

export interface StudentListItem {
  id: string;
  class_id: string;
  class_label: string;
  roll_no: number | null;
  full_name: string;
  father_name: string;
  father_phone: string;
  status: StudentStatus;
  source: 'APP' | 'GOOGLE_FORM';
  created_by_name: string | null;
}

export interface StudentCreated {
  student: Student;
  login_phone: string | null;
  one_time_pin: string | null;
  login_existing: boolean;
}

export interface StudentPayload {
  full_name: string;
  father_name: string;
  father_phone: string;
  student_phone: string | null;
  class_id: string;
  subject_ids: string[];
  join_date: string;
  dob: string | null;
  address: string | null;
  roll_no: number | null;
}

export interface IntakeSubmission {
  id: string;
  external_id: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'DUPLICATE';
  submitted_at: string;
  normalized: {
    full_name?: string;
    father_name?: string;
    father_phone?: string | null;
    student_phone?: string | null;
    class_text?: string;
    class_label?: string | null;
    subject_names?: string[];
    join_date?: string | null;
    dob?: string | null;
    address?: string | null;
    consent?: boolean;
  };
  validation_errors: { field: string; message: string }[];
  duplicate_student_ids: string[];
  consent_given_at: string | null;
  reviewed_at: string | null;
  reviewed_by_name: string | null;
  reject_reason: string | null;
  student_id: string | null;
  suggested_class_id: string | null;
  suggested_subject_ids: string[];
}

export function useStudent(id: string | null | undefined) {
  return useQuery({
    queryKey: ['student', id],
    queryFn: ({ signal }) => api.get<Student>(`/students/${id ?? ''}`, undefined, signal),
    enabled: Boolean(id),
  });
}
