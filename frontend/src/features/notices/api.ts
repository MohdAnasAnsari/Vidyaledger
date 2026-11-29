export type NoticeType = 'ASSIGNMENT' | 'NOTICE' | 'STUDY_MATERIAL';
export type Audience = 'CLASS' | 'STUDENTS' | 'ALL_SCHOOL';

export interface Notice {
  id: string;
  type: NoticeType;
  title: string;
  body: string;
  link_url: string | null;
  has_file: boolean;
  file_name: string | null;
  file_size: number | null;
  audience: Audience;
  due_date: string | null;
  author_name: string;
  created_at: string;
  updated_at: string;
  read_at: string | null;
  student_id: string | null;
  targets: string[];
  recipient_count: number;
  read_count: number;
}

export interface Feed {
  items: Notice[];
  page: number;
  limit: number;
  total: number;
  unread: number;
}

export function formatBytes(bytes: number | null): string {
  if (!bytes) return '';
  if (bytes < 1024 * 1024) return `${String(Math.max(1, Math.round(bytes / 1024)))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
