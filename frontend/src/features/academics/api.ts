import { useQuery } from '@tanstack/react-query';
import { api } from '../../lib/api';

export interface SubjectBrief {
  id: string;
  name: string;
  code: string;
}

export interface SchoolClass {
  id: string;
  session_id: string;
  name: string;
  section: string | null;
  label: string;
  display_order: number;
  subjects: SubjectBrief[];
  student_count: number;
}

export interface Assignment {
  id: string;
  teacher_user_id: string;
  teacher_name: string;
  class_id: string;
  class_label: string;
  subject_id: string | null;
  subject_name: string | null;
  is_class_teacher: boolean;
}

export function useClasses(options: { mine?: boolean; enabled?: boolean } = {}) {
  const mine = options.mine ?? false;
  return useQuery({
    queryKey: ['classes', { mine }],
    queryFn: ({ signal }) => api.get<SchoolClass[]>('/classes', { mine }, signal),
    enabled: options.enabled ?? true,
  });
}

export function useSubjects() {
  return useQuery({
    queryKey: ['subjects'],
    queryFn: ({ signal }) => api.get<SubjectBrief[]>('/subjects', undefined, signal),
  });
}

export function useAssignments(classId?: string) {
  return useQuery({
    queryKey: ['teacher-assignments', classId ?? 'all'],
    queryFn: ({ signal }) =>
      api.get<Assignment[]>('/teacher-assignments', { class_id: classId }, signal),
  });
}
