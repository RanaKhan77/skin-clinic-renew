// Shapes and reads of the checklists API (backend/app/modules/checklists: routes, schemas and service), for
// Settings › Checklists: the list, the template page with its builder and its version history (F-07-T5).
import { useQuery } from '@tanstack/react-query'
import type { QuestionKind } from '../../components/ui/questionTypes'
import { api, ApiError } from '../../lib/api'

export const PERMISSION = { manage: 'checklists.manage', settingsView: 'admin.settings.view' } as const

export type Template = { id: number; name: string; use: string; use_label: string; is_active: boolean; version: number }
export type TemplateRow = Template & { current_number: number | null; questions: number; not_ready: number }

export type OptionRow = { id: number; option_key: number; label: string; sort_order: number; is_active: boolean }
export type QuestionRow = {
  id: number
  question_key: number
  text: string
  kind: QuestionKind
  kind_label: string
  required: boolean
  sort_order: number
  is_active: boolean
  options: OptionRow[]
}
export type VersionRow = {
  id: number
  number: number
  /** The counter a save must send. */
  version: number
  used: boolean
  created_at: string
  created_by: number | null
  /** The keys of the active choice questions without an active option. */
  not_ready: number[]
  questions: QuestionRow[]
}
export type VersionSummary = { id: number; number: number; created_at: string; created_by: number | null; created_by_name: string | null; used: boolean }
export type Detail = { template: Template; current: VersionRow; versions: VersionSummary[] }
export type PastVersion = { template: Template; version: VersionRow }
export type SaveResult = { version: number; created: boolean; number: number; not_ready: number[] }

export const KIND_OPTIONS: { value: QuestionKind; label: string }[] = [
  { value: 'single_choice', label: 'Single choice' },
  { value: 'multiple_choice', label: 'Multiple choice' },
  { value: 'free_text', label: 'Free text' },
  { value: 'yes_no', label: 'Yes / No' },
]
export const isChoice = (kind: QuestionKind): boolean => kind === 'single_choice' || kind === 'multiple_choice'

export const keys = {
  all: ['checklists'] as const,
  list: ['checklists', 'list'] as const,
  detail: (id: number) => ['checklists', 'detail', id] as const,
  version: (id: number, number: number) => ['checklists', 'version', id, number] as const,
}

export function useChecklists() {
  return useQuery({ queryKey: keys.list, queryFn: () => api<{ items: TemplateRow[] }>('/checklists'), staleTime: 0 })
}

export function useChecklist(id: number) {
  return useQuery({ queryKey: keys.detail(id), queryFn: () => api<Detail>(`/checklists/${id}`), staleTime: 0 })
}

export function usePastVersion(id: number, number: number, enabled: boolean) {
  return useQuery({ queryKey: keys.version(id, number), queryFn: () => api<PastVersion>(`/checklists/${id}/versions/${number}`), staleTime: 0, enabled })
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))
