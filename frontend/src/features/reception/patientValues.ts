import type { PatientDetails } from './receptionApi'

// The patient's details while they are being typed: every value is a string. The request body is
// built from the filled fields (``toBody``) or the changed ones (``changes``).

export type PatientValues = {
  full_name: string
  mobile: string
  age: string
  date_of_birth: string
  gender_id: string
  alternate_phone: string
  email: string
  address: string
  country_id: string
  enquiry_source_id: string
  referral_agent_id: string
  referred_by: string
  notes: string
}
export type PatientField = keyof PatientValues
export type PatientErrors = Partial<Record<PatientField, string>>

export const EMPTY_PATIENT: PatientValues = {
  full_name: '', mobile: '', age: '', date_of_birth: '', gender_id: '', alternate_phone: '', email: '', address: '',
  country_id: '', enquiry_source_id: '', referral_agent_id: '', referred_by: '', notes: '',
}

const FIELDS = Object.keys(EMPTY_PATIENT) as PatientField[]
const NUMBER_FIELDS: PatientField[] = ['gender_id', 'country_id', 'enquiry_source_id', 'referral_agent_id']

/** The error key of a server field name, or null for a field this form does not have. */
export const patientFieldOf = (field: string | null): PatientField | null =>
  FIELDS.includes(field as PatientField) ? (field as PatientField) : null

/** What the registration form sends: the filled fields. A date of birth wins over an age. */
export function toBody(values: PatientValues): Record<string, string | number> {
  const body: Record<string, string | number> = {}
  for (const field of FIELDS) {
    const text = values[field].trim()
    if (!text) continue
    if (field === 'age' && values.date_of_birth.trim()) continue
    body[field] = NUMBER_FIELDS.includes(field) || field === 'age' ? Number(text) : text
  }
  return body
}

/** The details as the edit form shows them. An estimated date of birth is shown as the age only. */
export function valuesOf(p: PatientDetails): PatientValues {
  const text = (v: string | null) => v ?? ''
  const id = (v: number | null) => (v === null ? '' : String(v))
  return {
    full_name: p.full_name,
    mobile: text(p.mobile),
    age: p.age === null ? '' : String(p.age),
    date_of_birth: p.dob_is_estimated ? '' : text(p.date_of_birth),
    gender_id: id(p.gender_id),
    alternate_phone: text(p.alternate_phone),
    email: text(p.email),
    address: text(p.address),
    country_id: id(p.country_id),
    enquiry_source_id: id(p.enquiry_source_id),
    referral_agent_id: id(p.referral_agent_id),
    referred_by: text(p.referred_by),
    notes: text(p.notes),
  }
}

/** The fields that differ from ``before``, as a patch: a cleared field is sent as null. A changed
 *  date of birth wins over a changed age. */
export function changes(before: PatientValues, now: PatientValues): Record<string, string | number | null> {
  const patch: Record<string, string | number | null> = {}
  for (const field of FIELDS) {
    if (now[field].trim() === before[field].trim()) continue
    if (field === 'age' && now.date_of_birth.trim() !== before.date_of_birth.trim()) continue
    const text = now[field].trim()
    patch[field] = !text ? null : NUMBER_FIELDS.includes(field) || field === 'age' ? Number(text) : text
  }
  return patch
}
