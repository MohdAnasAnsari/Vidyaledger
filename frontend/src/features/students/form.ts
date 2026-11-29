import type { StudentPayload } from './api';

export const PHONE = /^[6-9]\d{9}$/;

export function cleanPhone(value: string): string {
  return value.replace(/\D/g, '').replace(/^(91|0)(?=\d{10}$)/, '');
}

export interface StudentFormValues {
  full_name: string;
  father_name: string;
  father_phone: string;
  student_phone: string;
  class_id: string;
  subject_ids: string[];
  join_date: string;
  dob: string;
  address: string;
  roll_no: string;
  consent_confirmed: boolean;
  save_as_draft: boolean;
}

export function toPayload(v: StudentFormValues): StudentPayload {
  return {
    full_name: v.full_name.trim(),
    father_name: v.father_name.trim(),
    father_phone: cleanPhone(v.father_phone),
    student_phone: v.student_phone.trim() ? cleanPhone(v.student_phone) : null,
    class_id: v.class_id,
    subject_ids: v.subject_ids,
    join_date: v.join_date,
    dob: v.dob || null,
    address: v.address.trim() || null,
    roll_no: v.roll_no.trim() ? Number(v.roll_no) : null,
  };
}
