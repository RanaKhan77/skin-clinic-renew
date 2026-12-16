// Shapes and calls of the bell API (backend/app/modules/notifications).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../lib/api'
import type { NotificationItem } from '../ui/NotificationList'

export type Notification = NotificationItem & {
  kind: string
  branch_id: number
  record_table: string | null
  record_id: string | null
  read_at: string | null
}
export type NotificationPage = { items: Notification[]; total: number; unread: number; page: number; page_size: number }
export type Unread = { unread: number; poll_seconds: number; enabled: boolean }

export const notificationKeys = {
  all: ['notifications'] as const,
  unread: ['notifications', 'unread'] as const,
  list: ['notifications', 'list'] as const,
}

/** The unread count, asked again every poll_seconds (a setting on the server). */
export function useUnread() {
  return useQuery({
    queryKey: notificationKeys.unread,
    queryFn: () => api<Unread>('/notifications/unread-count'),
    refetchInterval: (q) => (q.state.data?.poll_seconds ?? 60) * 1000,
    staleTime: 0,
  })
}

/** The first page of the user's notifications, loaded each time the list opens. */
export function useNotificationList() {
  return useQuery({
    queryKey: notificationKeys.list,
    queryFn: () => api<NotificationPage>('/notifications?page=1'),
    staleTime: 0,
    gcTime: 0,
  })
}

export function useMarkRead() {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: notificationKeys.all })
  const one = useMutation({
    mutationFn: (id: number) => api<Notification>(`/notifications/${id}/read`, { method: 'POST' }),
    onSettled: refresh,
  })
  const all = useMutation({
    mutationFn: () => api<{ marked: number; unread: number }>('/notifications/read-all', { method: 'POST' }),
    onSettled: refresh,
  })
  return { one, all }
}
