import { useQuery } from '@tanstack/react-query';
import { api } from '../../lib/api';

export interface AppNotification {
  id: string;
  type: string;
  title: string;
  body: string;
  deep_link: string | null;
  read_at: string | null;
  created_at: string;
}

export interface Inbox {
  items: AppNotification[];
  page: number;
  limit: number;
  total: number;
  unread: number;
}

/** Unread badge for the bell: refreshed every minute and when the app regains focus. */
export function useUnreadCount() {
  return useQuery({
    queryKey: ['notifications', 'unread'],
    queryFn: ({ signal }) =>
      api.get<Inbox>('/notifications', { unread_only: true, limit: 1 }, signal),
    select: (inbox) => inbox.unread,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
}
