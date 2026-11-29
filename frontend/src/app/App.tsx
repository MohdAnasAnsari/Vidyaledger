import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client';
import { RouterProvider } from 'react-router';
import { ToastProvider } from '../components/Toaster';
import { AuthProvider } from '../features/auth/AuthProvider';
import { CACHE_VERSION, OFFLINE_MAX_AGE, persister, shouldPersist } from '../lib/offlineCache';
import { queryClient } from '../lib/queryClient';
import { router } from './router';

export function App() {
  return (
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{
        persister,
        maxAge: OFFLINE_MAX_AGE,
        buster: CACHE_VERSION,
        dehydrateOptions: { shouldDehydrateQuery: shouldPersist },
      }}
    >
      <ToastProvider>
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      </ToastProvider>
    </PersistQueryClientProvider>
  );
}
