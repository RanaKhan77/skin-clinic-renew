import { Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { useSlots, type DoctorRef, type Slot } from './appointmentsApi'

// Doctor, date and time of a booking or a move: the times are the slots of that doctor's weekly
// timing on that day, with their state from the server (the slot rules live there, inv#9).

export type SlotValues = { doctorId: string; date: string; time: string }
export type SlotErrors = { doctor_id?: string; date?: string; start_time?: string }

type Choice = { value: string; label: string; disabled?: boolean }

// A taken slot is listed so the user sees why it cannot be chosen; only overbooking can pick it.
function timeOptions(slots: Slot[] | undefined, time: string, ownId: number | undefined, canOverbook: boolean): Choice[] {
  const list = (slots ?? [])
    .filter((s) => s.state === 'free' || s.state === 'taken')
    .map((s): Choice => {
      const own = ownId !== undefined && s.appointment_ids.includes(ownId)
      if (s.state === 'free') return { value: s.start, label: s.start }
      if (own) return { value: s.start, label: `${s.start} · current time` }
      const away = s.appointment_ids.length === 0 && (s.other_branch_ids ?? []).length > 0
      return { value: s.start, label: `${s.start} · Slot taken${away ? ' (other branch)' : ''}`, disabled: !canOverbook }
    })
  return slots === undefined ? [{ value: time, label: 'Loading…' }] : time === '' ? [{ value: '', label: 'Choose…' }, ...list] : list
}

export function SlotFields({
  branchId,
  doctors,
  values,
  errors,
  ownId,
  canOverbook,
  onChange,
}: {
  branchId: number
  doctors: DoctorRef[]
  values: SlotValues
  errors: SlotErrors
  /** The appointment being moved: its own slot is not "taken" for it. */
  ownId?: number
  /** A taken slot may be chosen (overbooking is on and the user may do it). */
  canOverbook: boolean
  onChange: (patch: Partial<SlotValues>) => void
}) {
  const doctorId = values.doctorId ? Number(values.doctorId) : null
  const slots = useSlots(branchId, doctorId, values.date)
  const options = timeOptions(doctorId === null || values.date === '' ? [] : slots.data?.slots, values.time, ownId, canOverbook)
  return (
    <>
      <Select
        label="Doctor"
        value={values.doctorId}
        error={errors.doctor_id}
        onChange={(e) => onChange({ doctorId: e.target.value, time: '' })}
        options={[{ value: '', label: 'Choose…' }, ...doctors.map((d) => ({ value: d.id, label: d.name }))]}
      />
      <TextField label="Date" type="date" value={values.date} error={errors.date} onChange={(e) => onChange({ date: e.target.value, time: '' })} />
      <Select
        label="Time"
        className="md:col-span-2"
        value={values.time}
        error={errors.start_time}
        onChange={(e) => onChange({ time: e.target.value })}
        options={options}
      />
      {slots.isError ? <Note tone="error">{slots.error.message}</Note> : null}
    </>
  )
}

/** The warning before an overbooking (PRD #55 req. 11): shown after the server answered "Slot taken". */
export function OverbookWarning() {
  return (
    <div role="alert">
      <Note tone="warn">This slot is taken. Book one more patient in it?</Note>
    </div>
  )
}
