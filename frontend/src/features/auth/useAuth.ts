import { useContext } from 'react';
import { AuthContext, type AuthContextValue } from './authContext';
import type { Me } from './types';

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>');
  return value;
}

/** For screens behind <RequireAuth>: the signed-in user, guaranteed. */
export function useMe(): Me {
  const { me } = useAuth();
  if (!me) throw new Error('useMe used outside an authenticated route');
  return me;
}

export function useFeature(flag: string): boolean {
  const { me } = useAuth();
  return me?.feature_flags[flag] ?? false;
}
