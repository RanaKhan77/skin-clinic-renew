// Shapes and reads of the assessments API (backend/app/modules/assessments: routes, reads and service), for the
// Assessment section of the patient panel, the assessment form and the assessment view (F-07-T5).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { NO_ANSWER, type AnswerValue, type QuestionDefinition, type QuestionKind } from '../../components/ui/questionTypes'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

export const PERMISSION = { view: 'assessments.view', fill: 'assessments.fill', update: 'assessments.update' } as const

export type Rights = Record<string, boolean>
/** A master value with whether it is still in use (a deactivated one stays on the versions that hold it). */
export type Named = { id: number; name: string; is_active: boolean }
export type VersionKind = 'filled' | 'carried_forward' | 'updated' | 'migrated'

/** An assessment with its latest version's number, kind, who and when. */
export type Summary = {
  id: number
  patient_id: number
  visit_id: number | null
  visit_number: string | null
  branch_id: number
  template_version_id: number
  template_number: number | null
  origin: string
  carried_from_id: number | null
  /** The counter a new version of the assessment must send. */
  version: number
  number: number
  kind: VersionKind
  filled_by: number | null
  filled_by_name: string | null
  filled_at: string
}

export type NamedFields = {
  primary_concern: Named | null
  secondary_concerns: Named[]
  treatment_interests: Named[]
  areas: Named[]
}

export type PanelVisit = {
  visit_id: number
  visit_number: string
  visited_at: string
  doctor_id: number | null
  doctor: string | null
  status: 'done' | 'not_done'
  assessment: Summary | null
  can_fill: boolean
}

export type Panel = {
  patient_id: number
  branch_id: number | null
  today: string | null
  patient_open: boolean
  visits: PanelVisit[]
  latest: (Summary & NamedFields) | null
  suggest_update: boolean
  can: Rights
  items: Summary[]
  total: number
  page: number
  page_size: number
}

export type TemplateOption = { id: number; option_key: number; label: string; sort_order: number; is_active: boolean }
export type TemplateQuestion = {
  id: number
  question_key: number
  text: string
  kind: QuestionKind
  kind_label: string
  required: boolean
  sort_order: number
  is_active: boolean
  options: TemplateOption[]
}
export type TemplateVersion = {
  id: number
  number: number
  /** The counter a fill must send, so a form opened before an in-place edit is refused. */
  version: number
  used: boolean
  template_id: number
  name: string | null
  ready: boolean
  not_ready: number[]
  questions: TemplateQuestion[]
}

export type Options = {
  branch_id: number | null
  today: string | null
  concerns: { id: number; name: string }[]
  areas: { id: number; name: string }[]
  treatment_categories: { id: number; name: string }[]
  template: TemplateVersion | null
  can: Rights
}

export type ApiAnswer = { question_id: number; text_value: string | null; yes_no: boolean | null; option_ids: number[] }
export type Content = {
  primary_concern_id: number | null
  secondary_concern_ids: number[]
  treatment_interest_ids: number[]
  area_ids: number[]
  observations: string | null
  answers: ApiAnswer[]
}
export type Changed = { fields: string[]; question_ids: number[] }

export type VersionOut = NamedFields & {
  number: number
  kind: VersionKind
  filled_by: number | null
  filled_by_name: string | null
  filled_at: string
  observations: string | null
  answers: ApiAnswer[]
  changed: Changed
}
export type VersionRow = { number: number; kind: VersionKind; filled_by: number | null; filled_by_name: string | null; filled_at: string; changed: Changed }

export type Detail = {
  assessment: Summary & { patient: { id: number; patient_number: string; full_name: string } | null }
  template: TemplateVersion
  latest: VersionOut
  versions: VersionRow[]
  can: Rights
}
export type VersionDetail = { assessment: Summary; version: VersionOut }

export type Prefill = {
  carried_from_id: number
  template: TemplateVersion
  content: Content
  last: { number: number; kind: VersionKind; filled_by: number | null; filled_by_name: string | null; filled_at: string; template_version_id: number }
}

export const keys = {
  all: ['assessments'] as const,
  options: (branchId: number | null | undefined) => ['assessments', 'options', branchId] as const,
  panel: (patientId: number, page: number) => ['assessments', 'panel', patientId, page] as const,
  detail: (id: number) => ['assessments', 'detail', id] as const,
  version: (id: number, number: number) => ['assessments', 'version', id, number] as const,
  prefill: (id: number) => ['assessments', 'prefill', id] as const,
}

export function useAssessmentOptions(enabled = true) {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<Options>('/assessments/options'), staleTime: 0, enabled })
}

export function usePatientAssessments(patientId: number, page = 1, enabled = true) {
  return useQuery({
    queryKey: keys.panel(patientId, page),
    queryFn: () => api<Panel>(`/patients/${patientId}/assessments?page=${page}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
    enabled,
  })
}

export function useAssessment(id: number, enabled = true) {
  return useQuery({ queryKey: keys.detail(id), queryFn: () => api<Detail>(`/assessments/${id}`), staleTime: 0, enabled })
}

export function useAssessmentVersion(id: number, number: number, enabled: boolean) {
  return useQuery({ queryKey: keys.version(id, number), queryFn: () => api<VersionDetail>(`/assessments/${id}/versions/${number}`), staleTime: 0, enabled })
}

export function usePrefill(id: number, enabled: boolean) {
  return useQuery({ queryKey: keys.prefill(id), queryFn: () => api<Prefill>(`/assessments/${id}/prefill`), staleTime: 0, enabled, retry: false })
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))

export const KIND_LABEL: Record<VersionKind, string> = {
  filled: 'Filled',
  carried_forward: 'Carried forward',
  updated: 'Updated',
  migrated: 'Migrated',
}

/** The names of the fixed fields a version can change, as the form labels them. */
export const FIELD_LABEL: Record<string, string> = {
  primary_concern_id: 'Main reason',
  secondary_concern_ids: 'Other concerns',
  treatment_interest_ids: 'Treatments of interest',
  area_ids: 'Areas of concern',
  observations: 'Reception observations',
}

/** "Main reason, Current medicines": what a version changed, by the names the screens use. */
export function changedText(changed: Changed, questions: TemplateQuestion[]): string {
  const byId = new Map(questions.map((q) => [q.id, q.text]))
  return [...changed.fields.map((f) => FIELD_LABEL[f] ?? f), ...changed.question_ids.map((id) => byId.get(id) ?? 'A question')].join(', ')
}

/** A master value, marked when it is no longer in use. */
export const namedText = (n: Named): string => (n.is_active ? n.name : `${n.name} (inactive)`)

/** The questions of a version as the question field takes them. */
export const questionDefinitions = (questions: TemplateQuestion[]): QuestionDefinition[] =>
  questions.map((q) => ({ id: q.id, text: q.text, kind: q.kind, required: q.required, is_active: q.is_active, options: q.options.map((o) => ({ id: o.id, label: o.label, is_active: o.is_active })) }))

/** An answer as the field holds it. */
export const answerValue = (a: ApiAnswer | undefined): AnswerValue =>
  a ? { text_value: a.text_value ?? '', yes_no: a.yes_no, option_ids: a.option_ids } : NO_ANSWER
