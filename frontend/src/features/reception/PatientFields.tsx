import type { ReactNode } from 'react'
import { Select } from '../../components/ui/Select'
import { TextArea, TextField } from '../../components/ui/TextField'
import type { Option, Options } from './receptionApi'
import type { PatientErrors, PatientField, PatientValues } from './patientValues'

// The patient's details as one form part, used by the registration form and the edit dialog
// (REQ-REG-003).

const CHOOSE = { value: '', label: 'Choose…' }
const choices = (list: Option[], first = CHOOSE) => [first, ...list.map((o) => ({ value: o.id, label: o.name }))]

export function PatientFields({
  values,
  errors,
  options,
  onChange,
  mobileNote,
}: {
  values: PatientValues
  errors: PatientErrors
  options: Options
  onChange: (field: PatientField, value: string) => void
  /** Shown under the mobile (the live duplicate check). */
  mobileNote?: ReactNode
}) {
  const set = (field: PatientField) => (e: { target: { value: string } }) => onChange(field, e.target.value)
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <TextField label="Full name" required className="md:col-span-2" autoComplete="off" value={values.full_name} error={errors.full_name} onChange={set('full_name')} />
      <div className="flex flex-col gap-2">
        <TextField label="Mobile" required inputMode="tel" autoComplete="off" value={values.mobile} error={errors.mobile} onChange={set('mobile')} />
      </div>
      <TextField label="Alternate or emergency phone" inputMode="tel" autoComplete="off" value={values.alternate_phone} error={errors.alternate_phone} onChange={set('alternate_phone')} />
      {mobileNote ? <div className="md:col-span-2">{mobileNote}</div> : null}
      <TextField label="Age (years)" inputMode="numeric" autoComplete="off" hint="Age or date of birth is needed." value={values.age} error={errors.age} onChange={set('age')} />
      <TextField label="Date of birth" type="date" value={values.date_of_birth} error={errors.date_of_birth} onChange={set('date_of_birth')} />
      <Select label="Gender" required value={values.gender_id} error={errors.gender_id} onChange={set('gender_id')} options={choices(options.genders)} />
      <TextField label="Email" type="email" autoComplete="off" value={values.email} error={errors.email} onChange={set('email')} />
      <TextArea label="Address" className="md:col-span-2" rows={2} value={values.address} error={errors.address} onChange={set('address')} />
      <Select label="Country" value={values.country_id} error={errors.country_id} onChange={set('country_id')} options={choices(options.countries, { value: '', label: 'Not set' })} />
      <Select label="How did they find us?" value={values.enquiry_source_id} error={errors.enquiry_source_id} onChange={set('enquiry_source_id')} options={choices(options.enquiry_sources, { value: '', label: 'Not set' })} />
      <Select label="Referral agent" value={values.referral_agent_id} error={errors.referral_agent_id} onChange={set('referral_agent_id')} options={choices(options.referral_agents, { value: '', label: 'None' })} />
      <TextField label="Referred by" autoComplete="off" value={values.referred_by} error={errors.referred_by} onChange={set('referred_by')} />
      <TextArea label="Comments" className="md:col-span-2" rows={2} value={values.notes} error={errors.notes} onChange={set('notes')} />
    </div>
  )
}
