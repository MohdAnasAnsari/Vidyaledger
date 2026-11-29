/**
 * Read-only offline views (brief §9): the last-loaded dues, payments, notices and attendance are
 * kept in localStorage and shown when the phone has no network. Writes always need the network.
 * Everything here is removed on logout, so the next person on a shared phone sees nothing.
 */
import { createAsyncStoragePersister } from '@tanstack/query-async-storage-persister';
import type { Query } from '@tanstack/react-query';
import type { Me } from '../features/auth/types';

const CACHE_KEY = 'vidyaledger.cache';
const ME_KEY = 'vidyaledger.me';
export const OFFLINE_MAX_AGE = 1000 * 60 * 60 * 24 * 7;
/** Bump when a cached response shape changes: old offline copies are then dropped. */
export const CACHE_VERSION = '1';

/** Query keys (first element) whose last result may be shown offline. */
const READ_ONLY = new Set([
  'ledger',
  'payments',
  'payment-claims',
  'notices',
  'notice',
  'notifications',
  'attendance-report',
  'teacher-month',
  'teacher-payments',
  'holidays',
]);

function storage(): Storage | undefined {
  try {
    window.localStorage.getItem(CACHE_KEY);
    return window.localStorage;
  } catch {
    return undefined; // private mode / blocked storage: no offline cache
  }
}

export const persister = createAsyncStoragePersister({
  storage: storage(),
  key: CACHE_KEY,
  throttleTime: 2000,
});

export function shouldPersist(query: Query): boolean {
  return query.state.status === 'success' && READ_ONLY.has(String(query.queryKey[0]));
}

export function saveMe(me: Me): void {
  try {
    storage()?.setItem(ME_KEY, JSON.stringify({ me, savedAt: Date.now() }));
  } catch {
    // quota / blocked: offline mode just won't be available
  }
}

export function loadMe(): Me | null {
  try {
    const raw = storage()?.getItem(ME_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as { me: Me; savedAt: number };
    return Date.now() - saved.savedAt < OFFLINE_MAX_AGE ? saved.me : null;
  } catch {
    return null;
  }
}

export function clearOffline(): void {
  try {
    storage()?.removeItem(ME_KEY);
    storage()?.removeItem(CACHE_KEY);
  } catch {
    // ignore
  }
}
