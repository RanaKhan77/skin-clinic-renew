// Shapes and reads of the F-03 settings API (backend/app/modules/settings/schemas.py) and of
// F-02's branding and licence endpoints (backend/app/modules/org/schemas.py).
import { useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'

export type SettingArea = { code: string; title: string; can_change: boolean }
export type SettingScope = 'organisation' | 'branch' | 'role' | 'user'
export type SettingType = 'bool' | 'int' | 'decimal' | 'text' | 'choice' | 'list' | 'time' | 'secret' | 'master_ref'

/** A row of a master offered by a master_ref setting (F-11); ``offered: false`` is the stored row that is no
 * longer offered for a new choice. */
export type MasterOption = { id: number; label: string; offered: boolean }

export type SettingEntry = {
  key: string
  area: string
  label: string
  help: string
  scope: SettingScope
  type: SettingType
  default: unknown
  minimum: unknown
  maximum: unknown
  choices: string[] | null
  nullable: boolean
  stage: 'built' | 'later'
  feature: string | null
  secret: boolean
  /** Read by the server for every organisation: shown read-only (decision 7760574233). */
  installation_only: boolean
  can_change: boolean
  value: unknown
  /** own: the target's value; organisation: the organisation-wide fallback; default: the registry. */
  source: 'own' | 'organisation' | 'default'
  version: number | null
  updated_by: number | null
  updated_by_name: string | null
  updated_at: string | null
  /** A master_ref setting (F-11): the master its value names and the rows offered in its select. */
  master?: string | null
  options?: MasterOption[] | null
}

/** The branch, role or user a scoped setting is shown and set for (none = organisation-wide). */
export type Target = { branch_id?: number; role_id?: number; user_id?: number }

export type NumberSeries = {
  id: number | null
  key: string
  label: string
  branch_id: number | null
  branch_code: string | null
  pattern: string
  padding: number
  reset_rule: 'never' | 'financial_year'
  period: string
  next_number: number
  preview: string
  version: number | null
}

export type PrintHeader = {
  branch_id: number
  name: string
  logo_file_id: number | null
  header_lines: string[]
  address: string | null
  phone: string | null
  email: string | null
  gstin: string | null
  drug_licence_numbers: string | null
}

export type Branding = {
  display_name: string | null
  logo_file_id: number | null
  accent_colour: string | null
  bill_header_lines: string | null
  version: number
}

export type Licence = {
  licence_holder: string | null
  licence_users_allowed: number | null
  licence_branches_allowed: number | null
  support_ends_on: string | null
  version: number
}

export const settingKeys = {
  areas: ['admin', 'settings', 'areas'] as const,
  list: (area: string, target: Target) => ['admin', 'settings', area, target] as const,
  series: ['admin', 'number-series'] as const,
  header: (branchId: number) => ['admin', 'print-header', branchId] as const,
  branding: (branchId: number | null) => ['admin', 'branding', branchId ?? 'organisation'] as const,
  licence: ['admin', 'licence'] as const,
}

export function targetQuery(target: Target): string {
  return (['branch_id', 'role_id', 'user_id'] as const)
    .filter((k) => target[k] !== undefined)
    .map((k) => `&${k}=${target[k]}`)
    .join('')
}

/** The part of the screen's target that applies to a setting's scope (the body of a change). */
export function targetFor(scope: SettingScope, target: Target): Target {
  if (scope === 'branch' && target.branch_id !== undefined) return { branch_id: target.branch_id }
  if (scope === 'role' && target.role_id !== undefined) return { role_id: target.role_id }
  if (scope === 'user' && target.user_id !== undefined) return { user_id: target.user_id }
  return {}
}

export const useAreas = () =>
  useQuery({ queryKey: settingKeys.areas, queryFn: () => api<SettingArea[]>('/admin/settings/areas') })
export const useNumberSeries = () =>
  useQuery({ queryKey: settingKeys.series, queryFn: () => api<NumberSeries[]>('/admin/number-series') })
export const usePrintHeader = (branchId: number | null) =>
  useQuery({
    queryKey: settingKeys.header(branchId ?? 0),
    queryFn: () => api<PrintHeader>(`/admin/print/header?branch_id=${branchId}`),
    enabled: branchId !== null,
  })
export const brandingPath = (branchId: number | null) =>
  branchId === null ? '/admin/organisation/branding' : `/admin/branches/${branchId}/branding`
export const useBranding = (branchId: number | null) =>
  useQuery({ queryKey: settingKeys.branding(branchId), queryFn: () => api<Branding>(brandingPath(branchId)) })
export const useLicence = () =>
  useQuery({ queryKey: settingKeys.licence, queryFn: () => api<Licence>('/admin/organisation/licence') })

/** A choice code as words: "same_day" → "Same day". The server sends codes, never texts. */
export function humanise(code: string): string {
  const words = code.replace(/_/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** A value as the row shows it in text. */
export function formatValue(entry: Pick<SettingEntry, 'type' | 'secret' | 'options'>, value: unknown): string {
  if (entry.secret) return value ? 'Stored, never shown' : 'Not set'
  if (value === null || value === undefined || value === '') return 'Not set'
  if (entry.type === 'bool') return value ? 'On' : 'Off'
  if (entry.type === 'master_ref') return entry.options?.find((o) => o.id === value)?.label ?? 'Not offered'
  if (entry.type === 'choice') return humanise(String(value))
  if (Array.isArray(value)) return value.length ? value.map((v) => humanise(String(v))).join(', ') : 'None'
  return String(value)
}

export function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}
