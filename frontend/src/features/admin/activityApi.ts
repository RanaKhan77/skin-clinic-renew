// Shapes and reads of Admin › Activity history (backend/app/modules/audit/routes.py).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'

export type ActivityRow = {
  id: number
  occurred_at: string
  user_id: number | null
  user_name: string | null
  branch_id: number | null
  branch_code: string | null
  branch_name: string | null
  action: string
  type_label: string
  table_name: string | null
  table_label: string | null
  record_id: string | null
  record_label: string | null
  description: string
  reason: string | null
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
}
export type ActivityPage = { items: ActivityRow[]; total: number; page: number; page_size: number }
export type ActivityOptions = {
  types: { code: string; label: string }[]
  users: { id: number; full_name: string }[]
  branches: { id: number; code: string; name: string }[]
  tables: { code: string; label: string }[]
}

/** The search as the screen holds it: '' means "any". */
export type ActivityFilters = {
  date_from: string
  date_to: string
  type: string
  user_id: string
  table: string
  record_id: string
  branch_id: string
}
export const NO_FILTERS: ActivityFilters = { date_from: '', date_to: '', type: '', user_id: '', table: '', record_id: '', branch_id: '' }

export function useActivityOptions() {
  return useQuery({ queryKey: ['activity', 'options'], queryFn: () => api<ActivityOptions>('/admin/activity/options') })
}

export function useActivity(filters: ActivityFilters, page: number) {
  return useQuery({
    queryKey: ['activity', 'search', filters, page],
    queryFn: () => {
      const params = new URLSearchParams()
      for (const [key, value] of Object.entries(filters)) if (value.trim()) params.set(key, value.trim())
      params.set('page', String(page))
      return api<ActivityPage>(`/admin/activity?${params}`)
    },
    placeholderData: keepPreviousData,
    staleTime: 0, // the log grows all the time: every search asks the server again
  })
}
