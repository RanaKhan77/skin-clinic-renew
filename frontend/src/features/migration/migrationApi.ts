// Shapes and reads of Admin › Migration › Master review (backend/app/modules/migration/review.py,
// routes.py; F-05-T4). Run and issue data are counts, ids and rule codes; master values and the
// old values of the value maps are shown because reviewing them is the purpose of the screen.
import { useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'

export const VIEW = 'migration.view'
export const MANAGE = 'migration.manage'

export type RunTable = { table: string; read: number; added: number; updated: number; unchanged: number; archived: number; issues: number }
export type RunSummary = {
  id: number
  kind: 'trial' | 'dry' | 'final'
  status: 'running' | 'succeeded' | 'stopped' | 'failed' | 'rolled_back'
  operator: string | null
  started_at: string | null
  finished_at: string | null
  masters_changed: boolean
  issues: number
  stop_reason: string | null
  tables?: RunTable[]
}
export type AddedField = { field: string; label: string; required: boolean; missing: number }
export type MasterCount = {
  key: string
  title: string
  admin_key: string | null
  loaded: number
  active: number
  inactive: number
  needs_attention: number
  added_fields: AddedField[]
}
export type InactiveRow = {
  master: string
  master_title: string
  record_id: number
  name: string
  legacy_table: string | null
  legacy_key: string | null
  reasons: { rule: string; field: string | null }[]
}
export type FieldToFill = { master: string; field: string; label: string; record_id: number; name: string; proposed: string | null }
export type ValueMapSummary = { kind: string; title: string; total: number; without_target: number; reviewed: number }
export type SeededList = { master: string; title: string; values: { id: number; name: string; is_active: boolean }[] }
export type Signoff = {
  state: 'none' | 'signed' | 'cleared'
  complete: boolean
  open: { value_maps_without_target: number; required_fields: number }
  run_id: number | null
  signed_by: string | null
  signed_at: string | null
  cleared_at: string | null
  cleared_by: 'run' | 'user' | null
}
export type Review = {
  /** Changes whenever anything the review shows changes; sent with the sign-off. */
  version: string
  last_run: RunSummary | null
  review_run_id: number | null
  masters: MasterCount[]
  inactive: InactiveRow[]
  to_fill: FieldToFill[]
  /** The lists stop at a technical limit; the totals and flags say when rows were left out. */
  inactive_total: number
  to_fill_total: number
  truncated: { inactive: boolean; to_fill: boolean }
  value_maps: ValueMapSummary[]
  seeded: SeededList[]
  signoff: Signoff
}
export type ValueMapItem = {
  id: number
  kind: string
  old_value: string
  source: string
  row_count: number
  target_id: number | null
  target_name: string | null
  not_a_value: boolean
  proposed_by: 'rule' | 'created' | 'none'
  reviewed: boolean
  version: number
}
export type ValueMapList = {
  kind: string
  title: string
  items: ValueMapItem[]
  targets: { id: number; name: string }[]
  /** False for a list whose every old value must be mapped (bill number series, role templates). */
  not_a_value_allowed: boolean
}

export const migrationKeys = {
  review: ['migration', 'review'] as const,
  maps: (kind: string) => ['migration', 'value-maps', kind] as const,
}

export function useReview() {
  return useQuery({ queryKey: migrationKeys.review, queryFn: () => api<Review>('/admin/migration/review'), staleTime: 0 })
}

export function useValueMaps(kind: string | undefined) {
  return useQuery({
    queryKey: migrationKeys.maps(kind ?? ''),
    queryFn: () => api<ValueMapList>(`/admin/migration/value-maps?kind=${encodeURIComponent(kind ?? '')}`),
    enabled: kind !== undefined,
    staleTime: 0,
  })
}

const RULE_TEXT: Record<string, string> = {
  inactive_in_source: 'Inactive in the current application',
  invalid_gst_rate: 'Not a valid GST rate',
  required: 'A required value was empty',
  unknown_reference: 'Points to a value that does not exist',
  duplicate_value: 'The same value exists twice',
  invalid_value: 'A value is not in the allowed form',
  out_of_range: 'A number is out of range',
  too_long: 'A value is too long',
  legacy_master_created: 'Built from a line that refers to a removed value',
}
/** A rule code as plain words; a code the screen does not know is shown as it is. */
export const ruleText = (rule: string, field: string | null) => `${RULE_TEXT[rule] ?? rule}${field ? ` (${field.replace(/_/g, ' ')})` : ''}`
