import { Select } from '../../components/ui/Select'
import { Hint } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { money } from '../masters/mastersApi'
import { AmountList, AmountRow, SummaryBox } from '../../components/ui/Detail'
import { chargeNote, useCharges, type Options } from './receptionApi'
import type { VisitChoice, VisitErrors } from './visitChoice'

// The visit part of Reception: doctor, department and visit type, and the charges due as the
// server works them out (REQ-REG-007). The screen never computes a charge.

const CHOOSE = { value: '', label: 'Choose…' }

export function VisitFields({
  options,
  choice,
  errors,
  onDoctor,
  onDepartment,
  onType,
}: {
  options: Options
  choice: VisitChoice
  errors: VisitErrors
  onDoctor: (value: string) => void
  onDepartment: (value: string) => void
  onType: (value: string) => void
}) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Select
        label="Doctor"
        required
        className="md:col-span-2"
        value={choice.doctorId}
        error={errors.doctor_id}
        onChange={(e) => onDoctor(e.target.value)}
        options={[CHOOSE, ...options.doctors.map((d) => ({ value: d.id, label: d.name }))]}
      />
      <Select
        label="Department"
        value={choice.departmentId}
        error={errors.department_id}
        onChange={(e) => onDepartment(e.target.value)}
        options={[{ value: '', label: 'Not set' }, ...options.departments.map((d) => ({ value: d.id, label: d.name }))]}
      />
      <Select
        label="Visit type"
        value={choice.typeId}
        error={errors.appointment_type_id}
        onChange={(e) => onType(e.target.value)}
        options={[{ value: '', label: 'Not set' }, ...options.appointment_types.map((t) => ({ value: t.id, label: t.name }))]}
      />
    </div>
  )
}

/** The consultation charge and registration fee due for the chosen doctor (and patient). */
export function ChargesPreview({ doctorId, patientId }: { doctorId: string; patientId: number | null }) {
  const id = doctorId ? Number(doctorId) : null
  const charges = useCharges(id, patientId)
  if (id === null) return <Hint>Choose a doctor to see the charges due.</Hint>
  return (
    <SummaryBox label="Charges due">
      {charges.isPending ? (
        <LoadingState label="Working out the charges…" />
      ) : charges.isError ? (
        <ErrorState title="The charges could not be worked out" message={charges.error.message} onRetry={() => void charges.refetch()} />
      ) : (
        <AmountList>
          <AmountRow label="Consultation charge" note={chargeNote(charges.data.consultation_fee_note)}>
            {money(charges.data.consultation_fee_due)}
          </AmountRow>
          <AmountRow label="Registration fee" note={chargeNote(charges.data.registration_fee_note)}>
            {money(charges.data.registration_fee_due)}
          </AmountRow>
        </AmountList>
      )}
    </SummaryBox>
  )
}
