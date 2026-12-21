import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, ensureOk, unwrap } from '../../api/client';
import type { components } from '../../api/schema';

export type NotificationOut = components['schemas']['NotificationOut'];

/** Cada cuánto se mira si hay notificaciones nuevas (y al volver a la pestaña). */
const POLL_MS = 30_000;
const KEY = ['notifications'] as const;

export function useUnreadCount(enabled: boolean) {
  return useQuery({
    queryKey: [...KEY, 'unread'],
    enabled,
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: true,
    queryFn: async () => unwrap(await api.GET('/api/v1/notifications/unread-count')),
  });
}

export function useNotifications(enabled: boolean) {
  return useQuery({
    queryKey: [...KEY, 'list'],
    enabled,
    queryFn: async () => unwrap(await api.GET('/api/v1/notifications', { params: { query: { limit: 20 } } })),
  });
}

export function useMarkRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: number | 'all') => {
      if (id === 'all') {
        ensureOk(await api.POST('/api/v1/notifications/read-all'));
      } else {
        ensureOk(
          await api.POST('/api/v1/notifications/{notification_id}/read', {
            params: { path: { notification_id: id } },
          }),
        );
      }
    },
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  });
}
