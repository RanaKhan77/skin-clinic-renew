// Shapes and reads of the Admin › Masters API (F-04; backend/app/modules/masters/routes.py and
// service.py). The catalogue (GET /admin/masters) is the single description of every master the
// user may see: its fields drive the lists, the generic form and the import (tech spec #25,
// Open architecture decision 1).
import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'

export type FieldType =
  | 'text'
  | 'long_text'
  | 'code'
  | 'int'
  | 'money'
  | 'rate'
  | 'quantity'
  | 'bool'
  | 'date'
  | 'time'
  | 'choice'
  | 'ref'
  | 'file'

export type FieldMeta = {
  name: string
  label: string
  type: FieldType
  required: boolean
  max_length: number | null
  minimum: string | number | null
  maximum: string | number | null
  choices: string[]
  ref: string | null
  unique: boolean
  in_list: boolean
  importable: boolean
  immutable: boolean
}

export type MasterMeta = {
  key: string
  title: string
  group: string
  kind: 'simple' | 'rich'
  fields: FieldMeta[]
  counts: { active: number; inactive: number }
  may_manage: boolean
  import_enabled: boolean
}

export type Values = Record<string, unknown>
export type UsedIn = { table: string; count: number }
export type MasterRow = {
  id: number
  version: number
  is_active: boolean
  locked: boolean
  system_code: string | null
  values: Values
  used_in?: UsedIn[]
  used?: number
}
export type RefOut = { id: number; name: string; is_active: boolean } | null
export type MasterRecord = MasterRow & { refs: Record<string, RefOut> }
export type RowPage = { items: MasterRow[]; total: number }
export type Status = 'all' | 'active' | 'inactive'

export type Rate = { id: number; version: number; amount: string; effective_from: string; is_active: boolean; may_withdraw: boolean }
export type Rates = { items: Rate[]; current: Rate | null }
export type Requirement = { id?: number; label: string; detail_type: string; required: boolean; sort_order: number | null }
export type Timing = {
  id?: number
  weekday: number
  start_time: string
  end_time: string
  slot_minutes: number | null
  break_start: string | null
  break_end: string | null
  valid_from: string | null
  valid_to: string | null
}
export type DoctorBranches = { version: number; branch_ids: number[] }
export type DoctorSchedule = { version: number; branch_id: number; rows: Timing[] }
export type DoctorUser = { version: number; user: { id: number; username: string; full_name: string } | null; has_hidden_user: boolean }

export type ImportRow = { row: number; action: 'add' | 'update' | 'unchanged'; key: string | null; errors: { field: string | null; code: string; message: string }[] }
export type ImportReport = {
  master: string
  file_name: string
  rows: ImportRow[]
  counts: { rows: number; add: number; update: number; unchanged: number; errors: number }
  saved?: number
  skipped?: number
}

/** The largest page the server returns (routes.MAX_PAGE): a picker reads one page of options. */
export const OPTIONS_LIMIT = 200
export const PAGE_SIZE = 50

/** The master opened when none is named: the prototype opens "Procedure and pricing". */
export const DEFAULT_MASTER = 'treatments'

/** The words for one record of the rich masters, for their Add button and form titles. */
const NOUN: Record<string, string> = {
  treatments: 'procedure',
  doctors: 'doctor',
  'corporate-discounts': 'scheme',
  'referral-agents': 'referral agent',
  'tax-rates': 'tax rate',
  investigations: 'investigation',
  'clinical-fields': 'clinical field',
  medicines: 'medicine',
  suppliers: 'supplier',
}
export const nounOf = (key: string) => NOUN[key] ?? 'entry'

/** The title of a rich master's form: "New procedure", "Edit doctor · Dr. A" (else "New entry ·
 *  <master>" and "Edit · <name>"). ``name`` is null for a new record. */
export function formTitle(meta: { key: string; title: string }, name: string | null): string {
  const noun = nounOf(meta.key)
  const known = noun !== 'entry'
  if (name === null) return known ? `New ${noun}` : `New entry · ${meta.title}`
  return known ? `Edit ${noun} · ${name}` : `Edit · ${name}`
}

/** The name of a record: its display field (``label`` for clinical fields, else ``name``). */
export function displayOf(meta: MasterMeta, values: Values): string {
  const field = meta.fields.find((f) => f.name === 'name') ?? meta.fields.find((f) => f.name === 'label') ?? meta.fields[0]
  return field ? String(values[field.name] ?? '') : ''
}

export const masterKeys = {
  catalogue: ['masters', 'catalogue'] as const,
  all: (key: string) => ['masters', 'rows', key] as const,
  rows: (key: string, q: string, status: Status, offset: number) => ['masters', 'rows', key, { q, status, offset }] as const,
  options: (key: string) => ['masters', 'rows', key, 'options'] as const,
  names: (key: string) => ['masters', 'rows', key, 'names'] as const,
  record: (key: string, id: number) => ['masters', 'record', key, id] as const,
  rates: (id: number) => ['masters', 'rates', id] as const,
  requirements: (id: number) => ['masters', 'requirements', id] as const,
  doctorBranches: (id: number) => ['masters', 'doctor-branches', id] as const,
  schedule: (id: number, branchId: number) => ['masters', 'schedule', id, branchId] as const,
  doctorUser: (id: number) => ['masters', 'doctor-user', id] as const,
}

export function rowsPath(key: string, params: { q?: string; status?: Status; limit?: number; offset?: number }): string {
  const p = new URLSearchParams()
  if (params.q?.trim()) p.set('q', params.q.trim())
  p.set('status', params.status ?? 'all')
  p.set('limit', String(params.limit ?? PAGE_SIZE))
  p.set('offset', String(params.offset ?? 0))
  return `/admin/masters/${key}?${p.toString()}`
}

export const useCatalogue = () =>
  useQuery({ queryKey: masterKeys.catalogue, queryFn: () => api<MasterMeta[]>('/admin/masters') })

export const useRows = (key: string, q: string, status: Status, offset: number) =>
  useQuery({
    queryKey: masterKeys.rows(key, q.trim(), status, offset),
    queryFn: () => api<RowPage>(rowsPath(key, { q, status, offset })),
    placeholderData: keepPreviousData,
  })

/** The active values of a master, offered for a new choice (a deactivated one is not). */
export const useOptions = (key: string | null, enabled = true) =>
  useQuery({
    queryKey: masterKeys.options(key ?? ''),
    queryFn: () => api<RowPage>(rowsPath(key ?? '', { status: 'active', limit: OPTIONS_LIMIT })),
    enabled: enabled && key !== null,
  })

/** Names of every value of the masters a list refers to (inactive ones too: a list shows the
 *  value a record holds), by master key and id. */
export function useNames(keys: string[], catalogue: MasterMeta[]): Record<string, Record<number, string>> {
  const known = keys.filter((k) => catalogue.some((m) => m.key === k))
  const results = useQueries({
    queries: known.map((k) => ({
      queryKey: masterKeys.names(k),
      queryFn: () => api<RowPage>(rowsPath(k, { status: 'all', limit: OPTIONS_LIMIT })),
    })),
  })
  const out: Record<string, Record<number, string>> = {}
  known.forEach((k, i) => {
    const meta = catalogue.find((m) => m.key === k)!
    out[k] = Object.fromEntries((results[i]?.data?.items ?? []).map((r) => [r.id, displayOf(meta, r.values)]))
  })
  return out
}

/** Labels of the tables a value is used in ("Used in"); any other table reads as records. */
const TABLE_WORDS: Record<string, [string, string]> = {
  doctor: ['doctor', 'doctors'],
  procedure_master: ['procedure', 'procedures'],
  medicine: ['medicine', 'medicines'],
  supplier: ['supplier', 'suppliers'],
  investigation: ['investigation', 'investigations'],
  state: ['state', 'states'],
  branch: ['branch', 'branches'],
}

/** A master's own child rows (a procedure's rates and required details, a doctor's branches and
 *  timings): part of the record, not a use of it, so "Used in" leaves them out. */
const OWN_ROWS = new Set(['procedure_rate', 'procedure_requirement', 'doctor_branch', 'doctor_schedule'])

/** The number of records that use a value, without its own child rows. */
export function usedCount(usedIn: UsedIn[] | undefined): number {
  return (usedIn ?? []).filter((u) => !OWN_ROWS.has(u.table)).reduce((n, u) => n + u.count, 0)
}

/** "Used in": the total, in the words of the one table that uses it, else as records. */
export function usedText(usedIn: UsedIn[] | undefined): string | null {
  const list = (usedIn ?? []).filter((u) => u.count > 0 && !OWN_ROWS.has(u.table))
  const total = list.reduce((n, u) => n + u.count, 0)
  if (total === 0) return null
  const words = list.length === 1 ? TABLE_WORDS[list[0]!.table] : undefined
  const [one, many] = words ?? ['record', 'records']
  return `${total} ${total === 1 ? one : many}`
}

const MONEY = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** An exact decimal from the server as rupees, e.g. "₹ 3,500.00" (the text is kept as sent when
 *  it is not a number). */
export function money(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = Number(value)
  return Number.isFinite(n) ? `₹ ${MONEY.format(n)}` : String(value)
}

/** A rate or percentage without trailing zeros: "10.000" reads "10". */
export function plainNumber(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  const text = String(value)
  return text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text
}

/** A list cell's text for a field's value. */
export function cellText(field: FieldMeta, value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (field.type === 'bool') return value ? 'Yes' : 'No'
  if (field.type === 'rate') return `${plainNumber(value)}%`
  return String(value)
}

export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
