export type Role = 'STUDENT' | 'TEACHER' | 'HEADMASTER';

export interface SchoolBrief {
  id: string;
  name: string;
  code: string;
}

export interface LinkedStudent {
  id: string;
  full_name: string;
  class_label: string | null;
  roll_no: number | null;
}

export interface Me {
  id: string;
  role: Role;
  full_name: string;
  phone: string;
  must_change_secret: boolean;
  school: SchoolBrief;
  /** Version token of the school's logo (GET /school/logo?v=…); null/absent = none. */
  school_logo?: string | null;
  feature_flags: Record<string, boolean>;
  students: LinkedStudent[];
}

export interface TokenResponse {
  status: 'ok';
  access_token: string;
  expires_in: number;
  user: Me;
}

export interface ChooseSchoolResponse {
  status: 'choose_school';
  schools: SchoolBrief[];
}

export type LoginKind = 'student' | 'staff';
