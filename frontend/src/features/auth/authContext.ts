import { createContext } from 'react';
import type { LoginKind, Me, SchoolBrief } from './types';

/** 'offline': no network at start-up; the last signed-in user's saved data is shown read-only. */
export type Status = 'loading' | 'waking' | 'anonymous' | 'authenticated' | 'offline';

export interface AuthContextValue {
  status: Status;
  me: Me | null;
  /** Student logins with several children: the child currently shown. */
  studentId: string | null;
  selectStudent: (id: string) => void;
  login: (input: {
    kind: LoginKind;
    phone: string;
    secret: string;
    schoolCode?: string;
  }) => Promise<{ chooseSchool: SchoolBrief[] } | null>;
  logout: () => Promise<void>;
  changeSecret: (current: string, next: string) => Promise<void>;
  reloadMe: () => Promise<void>;
  retryBoot: () => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
