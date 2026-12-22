// Shapes and reads of the appointments API (backend/app/modules/appointments: routes and service),
// for Reception › Appointments (F-08-T4).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import type { Tone } from '../../components/ui/Misc'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import type { Option } from '../reception/receptionApi'

export const PERMISSION = {
  view: 'appointments.view',
  manage: 'appointments.manage',
  schedule: 'appointments.schedule.manage',
  register: 'patients.manage',
} as const

export type DoctorRef = { id: number; name: string }
export type BranchOption = { id: number; code: string; name: string; doctors: DoctorRef[]; journeys_enabled: boolean }
/** An appointment type; the two flags come from Admin › Masters (F-10). */
export type ApptType = Option & { needs_journey: boolean; counts_as_session: boolean }
export type ApptOptions = {
  branches: BranchOption[]
  active_branch_id: number | null
  /** Treatment journeys are switched on at the active branch (F-10). */
  journeys_enabled: boolean
  /** Today on the active branch's clock ("YYYY-MM-DD"). */
  today: string | null
  appointment_types: ApptType[]
  default_appointment_type_id: number | null
  sources: { value: string; label: string }[]
  overbooking: boolean
  can_overbook: boolean
  missed_cutoff: string
}

export type Block = { kind: 'holiday' | 'leave'; id: number; name: string | null }
export type Appointment = {
  id: number
  branch_id: number
  doctor_id: number
  doctor: string | null
  /** Null when the user may not see patients (patients.view). */
  patient_id: number | null
  patient_name: string | null
  patient_number: string | null
  appointment_type_id: number
  appointment_type: string | null
  local_date: string
  start: string
  end: string
  starts_at: string
  ends_at: string
  status: string
  /** Missed on read: the job has not stored it yet. */
  missed_pending: boolean
  source: string
  overbooked: boolean
  note: string | null
  version: number
  /** The holiday or leave a Scheduled appointment falls in. */
  clash: Block | null
  rebooked_from_id: number | null
  /** The treatment journey it is linked to (F-10). */
  journey_id: number | null
  journey: { id: number; label: string } | null
  /** The follow-up it was booked from (F-16, REQ-FUP-006), or null. */
  follow_up_id?: number | null
  visit_id?: number | null
  arrived_at?: string | null
  missed_at?: string | null
}
export type SlotState = 'free' | 'taken' | 'past' | 'holiday' | 'leave'
export type Slot = {
  start: string
  end: string
  minutes: number
  state: SlotState
  appointment_ids: number[]
  /** The doctor's appointments at another branch that hold this slot: ids only, no patient. */
  other_branch_ids?: number[]
  block: Block | null
}
export type DayColumn = { doctor_id: number; doctor: string; slots: Slot[] }
export type DayView = {
  date: string
  today: string
  branch_id: number
  holiday: { id: number; name: string } | null
  columns: DayColumn[]
  appointments: Appointment[]
  cancelled: Appointment[]
}
export type SlotsOut = { doctor_id: number; doctor: string; branch_id: number; date: string; slots: Slot[] }

export type ApptEvent = {
  id: number
  kind: string
  at: string
  user_id: number | null
  user: string | null
  from_date: string | null
  from_start: string | null
  to_date: string | null
  to_start: string | null
  from_doctor: string | null
  to_doctor: string | null
  overbooked: boolean
  visit_id: number | null
  reason: string | null
}
export type Details = { appointment: Appointment; events: ApptEvent[] }
export type ArrivedItem = Appointment & { appointment_id: number; visit_number: string | null; arrival_time: string | null }
export type MissedOut = { from: string; to: string; branch_id: number; items: Appointment[] }

export type Holiday = { id: number; branch_id: number; holiday_date: string; name: string; is_active: boolean; version: number }
export type Leave = {
  id: number
  branch_id: number
  doctor_id: number
  doctor: string | null
  date_from: string
  date_to: string
  from_time: string | null
  to_time: string | null
  reason: string | null
  is_active: boolean
  version: number
}

export const STATUS_LABEL: Record<string, string> = {
  scheduled: 'Scheduled',
  arrived: 'Arrived',
  cancelled: 'Cancelled',
  missed: 'Missed',
  completed: 'Completed',
}
/** One meaning per colour (prototype rule): Scheduled teal, Arrived amber, Missed rose, Completed blue. */
export const STATUS_TONE: Record<string, Tone> = { scheduled: 'teal', arrived: 'amber', missed: 'rose', cancelled: 'grey', completed: 'blue' }
export const statusLabel = (status: string) => STATUS_LABEL[status] ?? status

export const keys = {
  all: ['appointments'] as const,
  options: (branchId: number | undefined) => ['appointments', 'options', branchId] as const,
  day: (branchId: number | undefined, date: string | null) => ['appointments', 'day', branchId, date] as const,
  slots: (branchId: number, doctorId: number, date: string) => ['appointments', 'slots', branchId, doctorId, date] as const,
  details: (id: number) => ['appointments', 'details', id] as const,
  arrived: (branchId: number | undefined) => ['appointments', 'arrived', branchId] as const,
  missed: (branchId: number | undefined, from: string | null, to: string | null) => ['appointments', 'missed', branchId, from, to] as const,
  attention: (branchId: number | undefined) => ['appointments', 'attention', branchId] as const,
  holidays: (branchId: number | undefined) => ['appointments', 'holidays', branchId] as const,
  leave: (branchId: number | undefined) => ['appointments', 'leave', branchId] as const,
}

export function useApptOptions() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<ApptOptions>('/appointments/options') })
}

/** One day of the active branch; ``date`` null is today on the branch's clock (the server's choice). */
export function useDay(date: string | null, enabled = true) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.day(branch?.id, date),
    queryFn: () => api<DayView>(date ? `/appointments/day?date=${date}` : '/appointments/day'),
    placeholderData: keepPreviousData,
    staleTime: 0,
    enabled,
  })
}

/** The slots of one doctor on a day, for the time pickers (booking and reschedule). */
export function useSlots(branchId: number | null, doctorId: number | null, date: string) {
  const ready = branchId !== null && doctorId !== null && date !== ''
  return useQuery({
    queryKey: keys.slots(branchId ?? 0, doctorId ?? 0, date),
    queryFn: () => api<SlotsOut>(`/appointments/slots?doctor_id=${doctorId}&date=${date}&branch_id=${branchId}`),
    enabled: ready,
    staleTime: 0,
  })
}

export function useDetails(id: number) {
  return useQuery({ queryKey: keys.details(id), queryFn: () => api<Details>(`/appointments/${id}`), staleTime: 0 })
}

export function useArrived() {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.arrived(branch?.id),
    queryFn: () => api<{ date: string; items: ArrivedItem[] }>('/appointments/arrived'),
    staleTime: 0,
  })
}

/** The missed list; a range the user has not set is the server's last seven days. */
export function useMissed(from: string | null, to: string | null) {
  const { branch } = useAuth()
  const query = [from ? `from=${from}` : null, to ? `to=${to}` : null].filter(Boolean).join('&')
  return useQuery({
    queryKey: keys.missed(branch?.id, from, to),
    queryFn: () => api<MissedOut>(`/appointments/missed${query ? `?${query}` : ''}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
}

export function useAttention() {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.attention(branch?.id),
    queryFn: () => api<{ items: Appointment[] }>('/appointments/attention'),
    staleTime: 0,
  })
}

export function useHolidays() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.holidays(branch?.id), queryFn: () => api<{ items: Holiday[] }>('/appointments/holidays'), staleTime: 0 })
}

export function useLeave() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.leave(branch?.id), queryFn: () => api<{ items: Leave[] }>('/appointments/leave'), staleTime: 0 })
}

/** The date a day or a week from ``iso`` ("YYYY-MM-DD"), by calendar arithmetic (no time zone). */
export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

/** A missed appointment that was rebooked or closed meanwhile (409 ``appointment_not_missed``). */
export const NOT_MISSED_TEXT = 'This appointment is no longer in the missed list: it was already rebooked or closed. The list has been refreshed.'

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))

/** Where the server's field names for a slot (doctor, date, time) land in a form. */
export const slotFieldOf = (field: string | null): 'doctor_id' | 'date' | 'start_time' | null =>
  field === 'doctor_id' || field === 'date' || field === 'start_time' ? field : null
