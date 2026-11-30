import { QueryClient } from '@tanstack/react-query';
import { ApiError } from './api';
import { OFFLINE_MAX_AGE } from './offlineCache';
import { onServerReady } from './serverWake';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // Kept as long as the offline copy may be shown (see offlineCache.ts).
      gcTime: OFFLINE_MAX_AGE,
      staleTime: 15_000,
      // Retry only while the server is waking up (Render cold start), never on 4xx.
      retry: (failureCount, error) =>
        error instanceof ApiError && error.isWaking && failureCount < 8,
      retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 15_000),
    },
    mutations: { retry: false },
  },
});

// Screens that failed while the server slept load again by themselves once it is up.
onServerReady(() => {
  void queryClient.refetchQueries({
    type: 'active',
    predicate: (query) => query.state.status === 'error',
  });
});
