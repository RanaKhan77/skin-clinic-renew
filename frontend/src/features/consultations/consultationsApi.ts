// Shapes and reads of the consultations API (backend/app/modules/consultations: routes, reads, notes, lifecycle), for
// Doctor › My patients, Doctor › Consultation, the case sheet and the journey view's Consultations section (F-09-T6).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

export const PERMISSION = { view: 'consultations.view', write: 'consultations.write', amend: 'consultations.amend' } as const

export type QueueStatus = 'waiting' | 'in_consultation' | 'done'
export type QueueRow = {
  visit_id: number
  visit_number: string
  patient_id: number
  patient_number: string
  full_name: string
  arrived_at: string
  /** The branch's wall-clock arrival time, "HH:MM". */
  arrival_time: string
  waiting_minutes: number | null
  journeys: { id: number; label: string }[]
  assessment_done: boolean
  consultation_id: number | null
  status: QueueStatus
}
export type LaterRow = {
  appointment_id: number
  patient_id: number
  patient_number: string
  full_name: string
  time: string
  journey_id: number | null
  journey: string | null
}
export type Queue = {
  linked_doctor: { id: number; name: string | null } | null
  branch_id: number
  today: string
  items: QueueRow[]
  later_today: LaterRow[]
  counts: { waiting: number; in_consultation: number; done: number; later_today: number; longest_wait: number | null }
}

export type ConsultationStatus = 'draft' | 'submitted' | 'reopened'
export type LinkedJourney = { journey_id: number; label: string | null; doctor: string | null; started_here: boolean }
export type LinkableJourney = { id: number; label: string | null; doctor: string | null }

export type VitalOut = { id: number; clinical_field_id: number; label: string | null; unit: string | null; value_number: string | null; value_text: string | null }
export type DiagnosisOut = { id: number; diagnosis_keyword_id: number | null; keyword: string | null; text: string | null; journey_id: number | null }
export type ProcedureOut = {
  id: number
  procedure_master_id: number
  procedure: string | null
  journey_id: number | null
  instructions: string | null
  planned_sessions: number | null
  planned_on: string | null
  planned_time: string | null
  acted_on_at: string | null
  acted_on_kind: string | null
}
export type LineOut = {
  id: number
  medicine_id: number
  medicine: string | null
  unit_id: number | null
  unit: string | null
  dosage: string | null
  days: number | null
  remarks: string | null
  journey_id: number | null
  acted_on_at: string | null
  acted_on_kind: string | null
}
export type InvestigationOut = { id: number; investigation_id: number; investigation: string | null; journey_id: number | null; remarks: string | null }
export type FollowUpKind = 'date' | 'interval' | 'not_required'
export type FollowUpOut = {
  id: number
  kind: FollowUpKind
  due_on: string | null
  interval_count: number | null
  interval_unit: 'days' | 'weeks' | 'months' | null
  journey_id: number | null
}
export type Content = {
  journeys: LinkedJourney[]
  vitals: VitalOut[]
  diagnoses: DiagnosisOut[]
  procedures: ProcedureOut[]
  prescription: { id: number; text: string | null; lines: LineOut[] } | null
  investigations: InvestigationOut[]
  follow_up: FollowUpOut | null
  billing_comment: string | null
  allergies: string | null
}

export const NOTE_FIELDS = [
  { field: 'complaints', label: 'Complaints' },
  { field: 'findings', label: 'Clinical observations' },
  { field: 'treatment_advised', label: 'Treatment advised' },
] as const
export type NoteName = (typeof NOTE_FIELDS)[number]['field']
export type NoteOut = { number: number; text: string; source: string; reviewed: boolean; saved_at: string }

export type VersionHead = {
  number: number
  submitted_by: number | null
  submitted_by_name: string | null
  submitted_at: string
  reopen_reason: string | null
  reopened_by: number | null
  reopened_by_name: string | null
  reopened_at: string | null
}
export type Can = { edit: boolean; reopen: boolean; start_journey: boolean; print: boolean }
export type ConsultationDetail = {
  consultation: {
    id: number
    patient_id: number
    visit_id: number | null
    branch_id: number
    doctor_id: number | null
    doctor: string | null
    consulted_on: string
    status: ConsultationStatus
    submitted_version: number
    version: number
    journeys_enabled: boolean
    journeys: LinkedJourney[]
    linkable_journeys: LinkableJourney[]
    can: Can
  }
  /** Which state ``content`` and ``notes`` are: the live draft, or the latest submitted version (a reader). */
  shown: { source: 'live' | 'version'; number: number | null }
  content: Content
  notes: Partial<Record<NoteName, NoteOut>>
  versions: VersionHead[]
}
export type VersionDetail = VersionHead & { consultation_id: number; content: Content; notes: Partial<Record<NoteName, NoteOut>> }

export type NoteVersion = {
  number: number
  text: string
  source: string
  saved_by: number | null
  saved_by_name: string | null
  saved_at: string
  reviewed: boolean
  reviewed_by: number | null
  reviewed_by_name: string | null
  reviewed_at: string | null
}

export type Options = {
  clinical_fields: { id: number; label: string; unit: string | null; field_type: 'number' | 'text'; normal_range: string | null; required: boolean }[]
  diagnosis_keywords: { id: number; name: string }[]
  investigations: { id: number; name: string }[]
  procedures: { id: number; name: string; default_sessions: number | null }[]
  units: { id: number; name: string }[]
  follow_up_kinds: FollowUpKind[]
  follow_up_units: string[]
  journeys_enabled: boolean | null
  today: string | null
  can: { write: boolean; add_keyword: boolean }
}
export type Medicine = { id: number; name: string; item_code: string | null; unit_id: number | null; unit: string | null; dosage: string | null; days: number | null }

export type EarlierConsultation = {
  id: number
  consulted_on: string
  branch_id: number
  doctor_id: number | null
  doctor: string | null
  status: ConsultationStatus
  number: number
  journeys: { journey_id: number; label: string | null }[]
  diagnoses: (string | null)[]
}
export type EarlierPage = { items: EarlierConsultation[]; page: number; page_size: number; total: number; has_more: boolean }

export type JourneyConsultation = {
  id: number
  consulted_on: string
  doctor_id: number | null
  doctor: string | null
  status: ConsultationStatus
  number: number
  submitted_at: string
  diagnoses: DiagnosisOut[]
  procedures: Pick<ProcedureOut, 'id' | 'procedure' | 'instructions' | 'planned_sessions'>[]
  prescription_lines: Pick<LineOut, 'id' | 'medicine' | 'dosage' | 'days'>[]
  investigations: InvestigationOut[]
  follow_up: Pick<FollowUpOut, 'id' | 'kind' | 'due_on'> | null
}

export type CaseSheet = {
  consultation_id: number
  number: number
  header: {
    name: string
    header_lines: string[]
    address: string | null
    phone: string | null
    email: string | null
    gstin: string | null
    drug_licence_numbers: string | null
  }
  paper_size: string
  consulted_on: string
  patient: { id: number; patient_number: string; title: string | null; full_name: string; age: number | null; gender: string | null; mobile: string | null; address: string | null }
  doctor: { name: string | null; registration_number: string | null }
  clinical: {
    complaints: string | null
    findings: string | null
    treatment_advised: string | null
    vitals: VitalOut[]
    diagnoses: DiagnosisOut[]
    procedures: ProcedureOut[]
    investigations: InvestigationOut[]
    follow_up: FollowUpOut | null
  }
  medicines: { medicine: string | null; unit: string | null; dosage: string | null; days: number | null; remarks: string | null }[]
  prescription_text: string | null
  journeys: (string | null)[]
  allergies: string | null
  footer: { consultant: string | null }
}

export const keys = {
  all: ['consultations'] as const,
  queue: (branchId: number | undefined) => ['consultations', 'queue', branchId] as const,
  options: (branchId: number | undefined) => ['consultations', 'options', branchId] as const,
  detail: (id: number) => ['consultations', 'detail', id] as const,
  version: (id: number, number: number) => ['consultations', 'version', id, number] as const,
  earlier: (patientId: number, journeyId: number | null, page: number) => ['consultations', 'earlier', patientId, journeyId, page] as const,
  forJourney: (journeyId: number) => ['consultations', 'journey', journeyId] as const,
  noteVersions: (id: number, field: string) => ['consultations', 'notes', id, field] as const,
  sheet: (id: number, number: number | null) => ['consultations', 'sheet', id, number] as const,
}

export function useQueue() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.queue(branch?.id), queryFn: () => api<Queue>('/consultations/queue'), staleTime: 0 })
}

export function useConsultationOptions() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<Options>('/consultations/options'), staleTime: 0 })
}

export function useConsultation(id: number) {
  return useQuery({ queryKey: keys.detail(id), queryFn: () => api<ConsultationDetail>(`/consultations/${id}`), staleTime: 0 })
}

export function useConsultationVersion(id: number, number: number, enabled: boolean) {
  return useQuery({ queryKey: keys.version(id, number), queryFn: () => api<VersionDetail>(`/consultations/${id}/versions/${number}`), staleTime: 0, enabled })
}

export function useEarlierConsultations(patientId: number, journeyId: number | null, enabled = true, page = 1) {
  return useQuery({
    queryKey: keys.earlier(patientId, journeyId, page),
    queryFn: () => api<EarlierPage>(`/patients/${patientId}/consultations?page=${page}${journeyId !== null ? `&journey_id=${journeyId}` : ''}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
    enabled,
  })
}

export function useJourneyConsultations(journeyId: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.forJourney(journeyId),
    queryFn: () => api<{ journey_id: number; items: JourneyConsultation[] }>(`/journeys/${journeyId}/consultations`),
    staleTime: 0,
    enabled,
  })
}

export function useNoteVersions(id: number, field: NoteName, enabled: boolean) {
  return useQuery({
    queryKey: keys.noteVersions(id, field),
    queryFn: () => api<{ field: string; versions: NoteVersion[] }>(`/consultations/${id}/notes/${field}/versions`),
    staleTime: 0,
    enabled,
  })
}

export function useCaseSheet(id: number, number: number | null) {
  return useQuery({
    queryKey: keys.sheet(id, number),
    queryFn: () => api<CaseSheet>(`/consultations/${id}/print${number !== null ? `?version=${number}` : ''}`),
    staleTime: 0,
    retry: false,
  })
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))

export const STATUS_LABEL: Record<ConsultationStatus, string> = { draft: 'Draft', submitted: 'Submitted', reopened: 'Reopened' }

/** "58.500" shown as "58.5". */
export function numberText(value: string | null): string {
  if (value === null) return ''
  const n = Number(value)
  return Number.isFinite(n) ? String(n) : value
}

/** "HH:MM:SS" as the time field holds it, "HH:MM". */
export const timeValue = (value: string | null): string => (value ? value.slice(0, 5) : '')

export const INTERVAL_UNITS = [
  { value: 'days', label: 'Days' },
  { value: 'weeks', label: 'Weeks' },
  { value: 'months', label: 'Months' },
] as const

/** "On 10 Jan 2027", "After 2 weeks" or "Not required": the follow-up as read-only views say it. */
export function followUpText(f: Pick<FollowUpOut, 'kind' | 'due_on'> & Partial<Pick<FollowUpOut, 'interval_count' | 'interval_unit'>>, formatDate: (iso: string) => string): string {
  if (f.kind === 'not_required') return 'Not required'
  const when = f.due_on ? formatDate(f.due_on) : ''
  if (f.kind === 'interval' && f.interval_count && f.interval_unit) return `After ${f.interval_count} ${f.interval_unit}${when ? ` (${when})` : ''}`
  return when
}

/** What a later feature did with an item (F-12 confirmed a procedure, F-15 dispensed a line). */
export function actedText(kind: string | null): string | null {
  if (kind === null) return null
  if (kind === 'confirmed') return 'Confirmed by reception'
  if (kind === 'dispensed') return 'Dispensed by pharmacy'
  return 'Acted on'
}
