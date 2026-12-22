// Shapes and reads of the follow-ups API (backend/app/modules/followups: routes and service), for
// Reception › Follow-ups, the journey page and the booking dialog (F-16, REQ-FUP-001 to 006).
import { useQuery } from '@tanstack/react-query'
import type { Tone } from '../../components/ui/Misc'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import type { Appointment } from '../appointments/appointmentsApi'
import type { BookPrefill } from '../appointments/BookingDialog'

export const PERMISSION = {
  view: 'followups.view',
  manage: 'followups.manage',
  create: 'followups.create',
  book: 'appointments.manage',
} as const

export type Tab = 'due' | 'overdue' | 'missed' | 'sessions' | 'closed'
export type Status = 'due' | 'overdue' | 'booked' | 'done' | 'closed'

export type FollowUpOptions = {
  outcomes: { id: number; name: string }[]
  lead_days: number
  grace_days: number
  today: string | null
  journeys_enabled: boolean
  tabs: Tab[]
}

export type Call = {
  id: number
  follow_up_id: number | null
  appointment_id: number | null
  journey_id: number | null
  outcome_id: number
  outcome: string | null
  next_call_on: string | null
  note: string | null
  called_at: string
  called_by: number | null
  by: string | null
}

export type FollowUp = {
  id: number
  version: number
  branch_id: number
  source: 'consultation' | 'manual' | 'session'
  consultation_id: number | null
  status: Status
  due_on: string
  purpose: string | null
  note: string | null
  /** Null when the user may not see patients (patients.view). */
  patient_id: number | null
  patient_name: string | null
  patient_number: string | null
  mobile: string | null
  journey_id: number | null
  journey: { id: number; label: string | null } | null
  from: string | null
  created_at: string
  last_call: Call | null
  appointment_id: number | null
  appointment: { id: number; local_date: string; start: string; status: string; doctor_id: number } | null
  booked_at: string | null
  done_at: string | null
  closed_at: string | null
  closed_by: number | null
  closed_by_name: string | null
  close_reason: string | null
  reopened_at: string | null
  reopened_by: number | null
  reopened_by_name: string | null
  reopen_reason: string | null
}

/** A missed appointment of F-08, with its follow-up link and its last call. */
export type MissedRow = Appointment & { follow_up_id: number | null; last_call: Call | null; mobile: string | null }

/** A journey with sessions not booked. ``id`` is the journey's id. */
export type SessionRow = {
  id: number
  version: number
  journey: { id: number; label: string | null }
  patient_id: number | null
  patient_name: string | null
  patient_number: string | null
  mobile: string | null
  doctor_id: number
  doctor: string | null
  planned: number | null
  completed: number
  attended: number
  left: number | null
  start_date: string
  last_call: Call | null
}

export type Counts = Record<Tab, number>
export type ListOut<T> = {
  tab: Tab
  branch_id: number
  today: string
  lead_days: number
  grace_days: number
  counts: Counts
  items: T[]
  total: number
  page: number
  page_size: number
}
export type Order = 'due' | 'next_call'

export type ComingAppointment = {
  id: number
  branch_id: number
  local_date: string
  start: string
  doctor_id: number
  doctor: string | null
  appointment_type: string | null
  journey_id: number | null
  journey: { id: number; label: string | null } | null
  follow_up_id: number | null
  version: number
}

/** What a call is logged against: exactly one of the three (the server refuses anything else). */
export type CallTarget =
  | { kind: 'follow_up'; id: number; patient: string | null }
  | { kind: 'appointment'; id: number; patient: string | null }
  | { kind: 'journey'; id: number; patient: string | null }

export const STATUS_LABEL: Record<Status, string> = { due: 'Due', overdue: 'Overdue', booked: 'Booked', done: 'Done', closed: 'Closed' }
/** One meaning per colour (prototype rule): Due amber, Overdue rose, Booked teal, Done green, Closed grey. */
export const STATUS_TONE: Record<Status, Tone> = { due: 'amber', overdue: 'rose', booked: 'teal', done: 'green', closed: 'grey' }

export const TAB_LABEL: Record<Tab, string> = { due: 'Due', overdue: 'Overdue', missed: 'Missed appointments', sessions: 'Sessions not booked', closed: 'Closed' }
export const TABS: Tab[] = ['due', 'overdue', 'missed', 'sessions', 'closed']

export const keys = {
  all: ['followups'] as const,
  options: (branchId: number | undefined) => ['followups', 'options', branchId] as const,
  list: (branchId: number | undefined, tab: Tab, q: string, page: number, order: Order) => ['followups', 'list', branchId, tab, q, page, order] as const,
  calls: (target: CallTarget) => ['followups', 'calls', target.kind, target.id] as const,
  journey: (journeyId: number) => ['followups', 'journey', journeyId] as const,
  coming: (patientId: number) => ['followups', 'coming', patientId] as const,
}

export function useFollowUpOptions() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<FollowUpOptions>('/followups/options'), staleTime: 0 })
}

export function useFollowUpList<T>(tab: Tab, q: string, page: number, order: Order) {
  const { branch } = useAuth()
  const query = new URLSearchParams({ tab, page: String(page), order })
  if (q) query.set('q', q)
  return useQuery({
    queryKey: keys.list(branch?.id, tab, q, page, order),
    queryFn: () => api<ListOut<T>>(`/followups?${query.toString()}`),
    // The page before is kept while the next page or a search loads, never the rows of another list.
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[3] === tab ? previous : undefined),
    staleTime: 0,
  })
}

const CALL_PARAM = { follow_up: 'follow_up_id', appointment: 'appointment_id', journey: 'journey_id' } as const

export function useCalls(target: CallTarget) {
  return useQuery({
    queryKey: keys.calls(target),
    queryFn: () => api<{ items: Call[] }>(`/followups/calls?${CALL_PARAM[target.kind]}=${target.id}`),
    staleTime: 0,
  })
}

/** A journey's follow-ups; asked with followups.view or followups.create. */
export function useJourneyFollowUps(journeyId: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.journey(journeyId),
    queryFn: () => api<{ journey_id: number; items: FollowUp[] }>(`/followups/journeys/${journeyId}`),
    staleTime: 0,
    enabled,
  })
}

/** The patient's coming appointments across all active treatments (REQ-FUP-004, AC-FUP-03). */
export function useComing(patientId: number | null) {
  return useQuery({
    queryKey: keys.coming(patientId ?? 0),
    queryFn: () => api<{ patient_id: number; items: ComingAppointment[] }>(`/followups/patients/${patientId}/coming`),
    staleTime: 0,
    enabled: patientId !== null,
  })
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))

/** Shown when the follow-up was booked, closed or done by someone else meanwhile (409 ``follow_up_not_open``). */
export const NOT_OPEN_TEXT = 'This follow-up is no longer open: it was already booked, closed or finished. The list has been refreshed.'

/** What the follow-up is for, with its treatment: "Test Acne Course · Review in 2 weeks". */
export const whatText = (f: Pick<FollowUp, 'journey' | 'purpose'>) => [f.journey?.label ?? 'General', f.purpose].filter(Boolean).join(' · ')

export const who = (name: string | null) => name ?? 'patient'

/** "No answer · 21 Dec 2026 · next call 24 Dec 2026", or "No call yet". */
export function lastCallText(call: Call | null): string {
  if (!call) return 'No call yet'
  const parts = [call.outcome ?? 'Call', formatDate(call.called_at)]
  if (call.next_call_on) parts.push(`next call ${formatDate(call.next_call_on)}`)
  return parts.join(' · ')
}

/** The booking dialog preset for a follow-up: its patient, its branch and its journey. */
export function bookFor(r: FollowUp): BookPrefill {
  return {
    branchId: r.branch_id,
    journeyId: r.journey_id ?? undefined,
    followUp: {
      id: r.id,
      version: r.version,
      patient: { id: r.patient_id!, patient_number: r.patient_number ?? '', full_name: r.patient_name ?? '', mobile: r.mobile },
      what: whatText(r),
    },
  }
}

const by = (name: string | null) => (name ? ` by ${name}` : '')

/** "Closed 22 Dec 2026 by Test Admin", or "" while it is not closed. */
export const closedText = (f: Pick<FollowUp, 'closed_at' | 'closed_by_name'>) => (f.closed_at ? `Closed ${formatDate(f.closed_at)}${by(f.closed_by_name)}` : '')

/** "Reopened 21 Dec 2026 by Test Reception", or "" if it was never reopened. */
export const reopenedText = (f: Pick<FollowUp, 'reopened_at' | 'reopened_by_name'>) =>
  f.reopened_at ? `Reopened ${formatDate(f.reopened_at)}${by(f.reopened_by_name)}` : ''

export const callTarget = (kind: CallTarget['kind'], id: number, patient: string | null): CallTarget => ({ kind, id, patient })
