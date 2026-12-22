// Shapes and reads of the patients API (backend/app/modules/patients: routes and service), for
// Reception › Register / search and Reception › Patients (F-06-T4).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

export type Option = { id: number; name: string; system_code: string | null }
export type DoctorOption = { id: number; name: string; department_id: number | null }

/** The pickers of Reception › Register and the two Settings the screens follow. */
export type Options = {
  genders: Option[]
  enquiry_sources: Option[]
  referral_agents: Option[]
  countries: Option[]
  appointment_types: Option[]
  doctors: DoctorOption[]
  departments: { id: number; name: string }[]
  page_size: number
  /** Settings › Registration: closing a duplicate into the kept patient is switched on. */
  close_duplicates: boolean
}

export type PatientLink = { id: number; patient_number: string; full_name: string }

/** A patient as search and the duplicate list answer it. */
export type PatientRow = {
  id: number
  patient_number: string
  title: string | null
  full_name: string
  age: number | null
  dob_is_estimated: boolean
  gender: string | null
  mobile: string | null
  branch_id: number
  registered_at: string
  last_visit: { visited_at: string; doctor: string } | null
  /** The kept patient of a closed duplicate; null when it is not closed, or when the user cannot
   *  see the kept patient's branch (review #47 F3). */
  closed_into: PatientLink | null
}
export type DuplicateRow = PatientRow & { reasons: string[] }
export type SearchResult = { items: PatientRow[]; total: number; page: number; page_size: number }
export type SearchFilter = 'all' | 'new_30_days' | 'closed'

export type PatientDocument = {
  id: number
  title: string | null
  document_type: string | null
  document_date: string | null
  notes: string | null
}

export type PatientDetails = {
  id: number
  patient_number: string
  title: string | null
  full_name: string
  mobile: string | null
  alternate_phone: string | null
  date_of_birth: string | null
  dob_is_estimated: boolean
  age: number | null
  gender_id: number | null
  gender: string | null
  email: string | null
  address: string | null
  country_id: number | null
  country: string | null
  notes: string | null
  enquiry_source_id: number | null
  enquiry_source: string | null
  referral_agent_id: number | null
  referral_agent: string | null
  referred_by: string | null
  first_visit_date: string | null
  registered_at: string
  branch_id: number
  is_active: boolean
  version: number
  opening_balance: string | null
  closed_into: PatientLink | null
  /** Set when the record is closed, even if the kept patient is not visible to this user. */
  closed_at: string | null
  closed_reason: string | null
  closed_records: PatientLink[]
  documents: PatientDocument[]
}

export type VisitRow = {
  id: number
  visit_number: string
  visited_at: string
  doctor: string
  branch: string
  department: string | null
  visit_type: string | null
  /** The follow-up the visit's appointment came from (F-16, REQ-FUP-006), or null. */
  follow_up_id?: number | null
}
export type VisitsPage = { items: VisitRow[]; total: number; page: number; page_size: number }

export type Charges = {
  consultation_fee_due: string
  consultation_fee_note: string | null
  registration_fee_due: string
  registration_fee_note: string | null
}

export type Slip = Charges & {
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
  visit_id: number
  patient_number: string
  title: string | null
  full_name: string
  age: number | null
  gender: string | null
  mobile: string | null
  visit_number: string
  visited_at: string
  /** The visit's date and time (24-hour "HH:MM") on the branch's clock, worked out by the server. */
  visit_date: string
  visit_time: string
  doctor: string | null
  department: string | null
  visit_type: string | null
}

/** What a dialog needs to know about the patient it acts on. */
export type PatientRef = { id: number; patient_number: string; full_name: string; mobile: string | null }
export const refOf = (p: Pick<PatientRow, 'id' | 'patient_number' | 'full_name' | 'mobile'>): PatientRef => ({
  id: p.id,
  patient_number: p.patient_number,
  full_name: p.full_name,
  mobile: p.mobile,
})

export const PERMISSION = { view: 'patients.view', manage: 'patients.manage', close: 'patients.close_duplicate' } as const

export const keys = {
  all: ['reception'] as const,
  options: (branchId: number | undefined) => ['reception', 'options', branchId] as const,
  search: (branchId: number | undefined, q: string, filter: SearchFilter, page: number) =>
    ['reception', 'search', branchId, q, filter, page] as const,
  details: (id: number) => ['reception', 'patient', id] as const,
  visits: (id: number, page: number) => ['reception', 'patient', id, 'visits', page] as const,
  charges: (branchId: number | undefined, doctorId: number | null, patientId: number | null) =>
    ['reception', 'charges', branchId, doctorId, patientId] as const,
  duplicates: (branchId: number | undefined, body: unknown) => ['reception', 'duplicates', branchId, body] as const,
}

/** The text after the user stopped typing for ``ms``: a search runs on it, not on every key. */
export function useDebounced<T>(value: T, ms = 250): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms)
    return () => window.clearTimeout(timer)
  }, [value, ms])
  return settled
}

export function useReceptionOptions() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<Options>('/reception/options') })
}

/** Search and the list: the text and the filter travel in the request body, never in the address. */
export function usePatientSearch(q: string, filter: SearchFilter, page: number, enabled = true) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.search(branch?.id, q, filter, page),
    queryFn: () => api<SearchResult>('/patients/search', { method: 'POST', json: { q, filter, page } }),
    placeholderData: keepPreviousData,
    enabled,
  })
}

/** The patient as the server holds it now, with the version an edit, close or reopen must send. */
export function usePatientDetails(id: number) {
  return useQuery({ queryKey: keys.details(id), queryFn: () => api<PatientDetails>(`/patients/${id}`), staleTime: 0 })
}

export function usePatientVisits(id: number, page: number) {
  return useQuery({
    queryKey: keys.visits(id, page),
    queryFn: () => api<VisitsPage>(`/patients/${id}/visits?page=${page}`),
    placeholderData: keepPreviousData,
  })
}

/** The charges due for a doctor (and a patient, for a free revisit), worked out by the server. */
export function useCharges(doctorId: number | null, patientId: number | null) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.charges(branch?.id, doctorId, patientId),
    queryFn: () =>
      api<Charges>('/visits/charges', {
        method: 'POST',
        json: patientId === null ? { doctor_id: doctorId } : { doctor_id: doctorId, patient_id: patientId },
      }),
    enabled: doctorId !== null,
    staleTime: 0,
  })
}

/** Why a possible duplicate was listed (the server's reason codes). */
export const REASON_LABEL: Record<string, string> = {
  same_mobile: 'Same mobile',
  similar_name_same_dob: 'Similar name and date of birth',
}

/** The possible duplicates a refused save returned (409 ``possible_duplicates``), or null. */
export function duplicatesOf(err: unknown): DuplicateRow[] | null {
  if (!(err instanceof ApiError) || err.code !== 'possible_duplicates') return null
  const items = err.details?.items
  return Array.isArray(items) ? (items as DuplicateRow[]) : []
}

/** Words for the server's notes on a charge that is not due. */
const NOTE_LABEL: Record<string, string> = {
  free_revisit: 'Free revisit',
  registration_valid: 'Registration is still valid',
}
export const chargeNote = (note: string | null): string | null => (note ? (NOTE_LABEL[note] ?? note.replaceAll('_', ' ')) : null)
