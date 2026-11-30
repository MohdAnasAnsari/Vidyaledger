import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  ApiError,
  api,
  configureSessionHandlers,
  refreshSession,
  setAccessToken,
} from '../../lib/api';
import { AuthContext, type AuthContextValue, type Status } from './authContext';
import { clearOffline, loadMe, saveMe } from '../../lib/offlineCache';
import { disablePush } from '../../lib/push';
import { whenServerReady } from '../../lib/serverWake';
import type { ChooseSchoolResponse, Me, TokenResponse } from './types';

const STUDENT_KEY = 'vidyaledger.student';

function readStudent(): string | null {
  try {
    return sessionStorage.getItem(STUDENT_KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>('loading');
  const [me, setMe] = useState<Me | null>(null);
  const [studentId, setStudentId] = useState<string | null>(readStudent);
  const [bootAttempt, setBootAttempt] = useState(0);

  const applySession = useCallback((payload: TokenResponse) => {
    setAccessToken(payload.access_token);
    setMe(payload.user);
    setStatus('authenticated');
  }, []);

  const clearSession = useCallback(() => {
    setAccessToken(null);
    setMe(null);
    setStatus('anonymous');
    queryClient.clear();
    clearOffline();
  }, [queryClient]);

  // Keep the signed-in user for offline start-ups (cleared on logout / lost session).
  useEffect(() => {
    if (status === 'authenticated' && me) saveMe(me);
  }, [status, me]);

  // Back online after an offline start-up: resume the real session.
  useEffect(() => {
    if (status !== 'offline') return;
    const resume = () => {
      setStatus('loading');
      setBootAttempt((n) => n + 1);
    };
    window.addEventListener('online', resume);
    return () => window.removeEventListener('online', resume);
  }, [status]);

  useEffect(() => {
    configureSessionHandlers({
      onSessionLost: clearSession,
      onTokenRefreshed: (payload) => {
        setMe((payload as TokenResponse).user);
      },
    });
  }, [clearSession]);

  // Boot: try to resume the session from the refresh cookie.
  useEffect(() => {
    let cancelled = false;
    const offlineStart = (): boolean => {
      const saved = navigator.onLine ? null : loadMe();
      if (!saved) return false;
      setMe(saved);
      setStatus('offline');
      return true;
    };
    // Read through a function: `cancelled` can change while we await the server.
    const isCancelled = () => cancelled;
    const attempt = async (tries: number) => {
      if (offlineStart()) return;
      try {
        const ok = await refreshSession();
        if (cancelled) return;
        // Someone may have logged in while we waited for a sleeping server: keep that session.
        if (!ok) setStatus((s) => (s === 'authenticated' ? s : 'anonymous'));
        else setStatus('authenticated');
      } catch (error) {
        if (cancelled || offlineStart()) return;
        if (error instanceof ApiError && error.isWaking && tries < 6) {
          // Asleep (Render cold start): the splash shows the countdown; resume once it answers.
          setStatus('waking');
          await whenServerReady();
          if (!isCancelled()) void attempt(tries + 1);
        } else {
          const next = error instanceof ApiError && error.isWaking ? 'waking' : 'anonymous';
          setStatus((s) => (s === 'authenticated' ? s : next));
        }
      }
    };
    void attempt(0);
    return () => {
      cancelled = true;
    };
  }, [bootAttempt]);

  // The child shown for a student login: the stored choice if still linked, else the only child.
  const effectiveStudentId = useMemo(() => {
    if (me?.role !== 'STUDENT') return null;
    const ids = me.students.map((s) => s.id);
    if (studentId && ids.includes(studentId)) return studentId;
    return ids.length === 1 ? (ids[0] ?? null) : null;
  }, [me, studentId]);

  const selectStudent = useCallback((id: string) => {
    setStudentId(id);
    try {
      sessionStorage.setItem(STUDENT_KEY, id);
    } catch {
      // ignore
    }
  }, []);

  const login = useCallback<AuthContextValue['login']>(
    async ({ kind, phone, secret, schoolCode }) => {
      const result = await api.post<TokenResponse | ChooseSchoolResponse>(
        '/auth/login',
        { kind, phone, secret, school_code: schoolCode ?? null },
        { noRefresh: true },
      );
      if (result.status === 'choose_school') return { chooseSchool: result.schools };
      queryClient.clear();
      applySession(result);
      return null;
    },
    [applySession, queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await disablePush();
      await api.post('/auth/logout', undefined, { noRefresh: true });
    } finally {
      try {
        sessionStorage.removeItem(STUDENT_KEY);
      } catch {
        // ignore
      }
      setStudentId(null);
      clearSession();
    }
  }, [clearSession]);

  const changeSecret = useCallback(
    async (current: string, next: string) => {
      const result = await api.post<TokenResponse>('/auth/change-secret', {
        current_secret: current,
        new_secret: next,
      });
      applySession(result);
    },
    [applySession],
  );

  const reloadMe = useCallback(async () => {
    setMe(await api.get<Me>('/me'));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      me,
      studentId: effectiveStudentId,
      selectStudent,
      login,
      logout,
      changeSecret,
      reloadMe,
      retryBoot: () => {
        setStatus('loading');
        setBootAttempt((n) => n + 1);
      },
    }),
    [status, me, effectiveStudentId, selectStudent, login, logout, changeSecret, reloadMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
