import { QueryClient } from '@tanstack/react-query';
import { ApiError } from './api';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 15_000,
      // Retry only while the server is waking up (Render cold start), never on 4xx.
      retry: (failureCount, error) =>
        error instanceof ApiError && error.isWaking && failureCount < 8,
      retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 15_000),
    },
    mutations: { retry: false },
  },
});
