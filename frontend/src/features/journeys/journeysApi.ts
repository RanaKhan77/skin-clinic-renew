// Shapes and reads of the journeys API (backend/app/modules/journeys: routes, reads and service), for
// the Journeys section of the patient panel, the journey view and Reception › Treatments (F-10-T5).
import { keepPreviousData, useInfiniteQuery, useQuery } from '@tanstack/react-query'
import type { Tone } from '../../components/ui/Misc'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'

export const PERMISSION = {
  view: 'journeys.view',
  viewAll: 'journeys.view_all',
  create: 'journeys.create',
  notesView: 'journeys.notes.view',
  sessionsView: 'journeys.sessions.view',
} as const

export type JourneyStatus = 'active' | 'on_hold' | 'completed' | 'discontinued'

export type Progress = {
  /** Completed sessions: the only ones that count. */
  done: number
  /** Attended and awaiting completion. */
  attended: number
  planned: number | null
  last_visit: string | null
  next_visit: string | null
  next_appointment_id: number | null
  next_date: string | null
  next_time: string | null
}

export type Journey = {
  id: number
  patient_id: number
  branch_id: number
  treatment_category_id: number
  treatment_category: string | null
  treatment_id: number | null
  treatment: string | null
  doctor_id: number
  doctor: string | null
  start_date: string
  planned_sessions: number | null
  status: JourneyStatus
  status_label: string
  origin: string
  closed_at: string | null
  /** False while the switch is off at the journey's branch: readable, not changeable. */
  writable: boolean
  version: number
  progress: Progress
}
export type JourneyRow = Journey & { patient_name?: string | null; patient_number?: string | null }

export type JourneyOptions = {
  branch_id: number | null
  enabled: boolean
  today: string | null
  categories: { id: number; name: string; default_sessions: number | null }[]
  treatments: { id: number; name: string; treatment_category_id: number | null; default_sessions: number | null }[]
  doctors: { id: number; name: string }[]
  statuses: { value: JourneyStatus; label: string }[]
  require_treatment: boolean
  max_future_start_days: number
  can: Record<string, boolean>
  doctor_id: number | null
}

export type ScheduledAppointment = { id: number; date: string; time: string; doctor: string | null; type: string | null }
export type Note = { id: number; kind: string; text: string; author: string | null; written_at: string }
export type Actions = {
  edit: boolean
  hold: boolean
  resume: boolean
  complete: boolean
  discontinue: boolean
  reopen: boolean
  add_note: boolean
  record_session: boolean
  undo_session: boolean
  complete_session: boolean
}
export type JourneyDetail = {
  journey: Journey
  patient: { id: number; name: string; number: string } | null
  scheduled: ScheduledAppointment[]
  actions: Actions
  /** Only with journeys.notes.view. */
  notes?: Note[]
}

export type JourneySession = {
  id: number
  appointment_id: number | null
  session_date: string
  status: 'attended' | 'completed' | 'undone'
  source: 'appointment' | 'manual'
  number: number | null
  completed_at: string | null
  completed_by_name: string | null
  /** The undo reason, only with journeys.notes.view. */
  reason: string | null
  version: number
}
export type SessionList = { items: JourneySession[]; progress: Progress }

export type TimelineItem = {
  source: 'journey' | 'appointment' | 'consultation'
  event_id: number
  kind: string
  label: string
  at: string
  user: string | null
  fields: string | null
  appointment: { date: string; time: string; doctor: string | null; type: string | null } | null
  /** A submitted version of a consultation covering the journey (F-09): its id, for the link. */
  consultation_id?: number | null
}
export type TimelinePage = { items: TimelineItem[]; page: number; page_size: number; total: number; has_more: boolean }

export type ActiveJourney = { id: number; label: string; doctor: string | null; start_date: string; branch_id: number }

export type SearchResult = {
  items: JourneyRow[]
  total: number
  page: number
  page_size: number
  counts: Record<JourneyStatus, number>
}
export type SearchFilter = { status: JourneyStatus; category: number | null; doctor: number | null; q: string; page: number }

export const STATUS_TONE: Record<JourneyStatus, Tone> = { active: 'green', on_hold: 'amber', completed: 'blue', discontinued: 'grey' }

export const keys = {
  all: ['journeys'] as const,
  options: (branchId: number | undefined) => ['journeys', 'options', branchId] as const,
  patient: (patientId: number) => ['journeys', 'patient', patientId] as const,
  active: (patientId: number | null, branchId: number | null) => ['journeys', 'active', patientId, branchId] as const,
  detail: (id: number) => ['journeys', 'detail', id] as const,
  sessions: (id: number) => ['journeys', 'sessions', id] as const,
  timeline: (id: number) => ['journeys', 'timeline', id] as const,
  search: (branchId: number | undefined, f: SearchFilter) => ['journeys', 'search', branchId, f] as const,
}

export function useJourneyOptions(enabled = true) {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<JourneyOptions>('/journeys/options'), enabled })
}

export function usePatientJourneys(patientId: number, enabled = true) {
  return useQuery({
    queryKey: keys.patient(patientId),
    queryFn: () => api<{ items: Journey[] }>(`/patients/${patientId}/journeys`),
    staleTime: 0,
    enabled,
  })
}

/** The patient's Active journeys the user may link a booking to (empty while the switch is off). */
export function useActiveJourneys(patientId: number | null, branchId: number | null) {
  return useQuery({
    queryKey: keys.active(patientId, branchId),
    queryFn: () => api<{ items: ActiveJourney[] }>(`/journeys/active?patient_id=${patientId}&branch_id=${branchId}`),
    enabled: patientId !== null && branchId !== null,
    staleTime: 0,
  })
}

export function useJourney(id: number) {
  return useQuery({ queryKey: keys.detail(id), queryFn: () => api<JourneyDetail>(`/journeys/${id}`), staleTime: 0 })
}

export function useSessions(id: number, enabled: boolean) {
  return useQuery({ queryKey: keys.sessions(id), queryFn: () => api<SessionList>(`/journeys/${id}/sessions`), staleTime: 0, enabled })
}

/** The timeline a page at a time; "Load more" asks for the next. */
export function useTimeline(id: number) {
  return useInfiniteQuery({
    queryKey: keys.timeline(id),
    queryFn: ({ pageParam }) => api<TimelinePage>(`/journeys/${id}/timeline?page=${pageParam}`),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.has_more ? last.page + 1 : undefined),
    staleTime: 0,
  })
}

export function useJourneySearch(filter: SearchFilter) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.search(branch?.id, filter),
    queryFn: () =>
      api<SearchResult>('/journeys/search', {
        json: {
          status: filter.status,
          ...(filter.category !== null ? { treatment_category_id: filter.category } : {}),
          ...(filter.doctor !== null ? { doctor_id: filter.doctor } : {}),
          q: filter.q,
          page: filter.page,
        },
      }),
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))

/** "Treatment" with its category under it, or the category alone for a journey without a treatment. */
export const journeyTitle = (j: Pick<Journey, 'treatment' | 'treatment_category'>) => j.treatment ?? j.treatment_category ?? 'Journey'

/** "3 of 6 sessions", or "3 sessions done" for a journey with no plan. */
export function progressText(p: Progress): string {
  if (p.planned !== null) return `${p.done} of ${p.planned} ${p.planned === 1 ? 'session' : 'sessions'}`
  return `${p.done} ${p.done === 1 ? 'session' : 'sessions'} done`
}
/** "Next 22 Dec 2026 09:00", or what is missing for the status. */
export function nextText(status: JourneyStatus, p: Progress): string {
  if (p.next_date) return `Next ${formatDate(p.next_date)}${p.next_time ? ` ${p.next_time}` : ''}`
  return status === 'active' ? 'Next session not booked' : ''
}
export const attendedText = (p: Progress): string | null => (p.attended > 0 ? `${p.attended} attended, awaiting completion` : null)
