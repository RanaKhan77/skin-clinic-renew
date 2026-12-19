import { Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { formatDate } from '../../lib/format'
import { useActiveJourneys, type ActiveJourney } from '../journeys/journeysApi'

// The Journey field of the booking and reschedule dialogs (PRD #62 req. 11, 12; AC-APT-03): the patient's Active
// journeys that the user may see. Required when the appointment type needs a journey; otherwise
// "No journey" is offered. The server checks the rule again and names this field in a refusal.

export const JOURNEY_REQUIRED_TEXT = "Choose the patient's treatment journey for this appointment type."

const optionLabel = (j: ActiveJourney) => `${j.label}${j.doctor ? ` · ${j.doctor}` : ''} · since ${formatDate(j.start_date)}`

export function JourneyField({
  patientId,
  branchId,
  needs,
  value,
  error,
  onChange,
}: {
  patientId: number
  branchId: number
  /** The appointment type needs a journey. */
  needs: boolean
  value: string
  error?: string
  onChange: (value: string) => void
}) {
  const journeys = useActiveJourneys(patientId, branchId)
  if (journeys.isPending) return <Note tone="info">Loading the patient's journeys…</Note>
  if (journeys.isError) return <Note tone="error">{journeys.error.message}</Note>
  const items = journeys.data.items
  if (items.length === 0)
    return needs ? (
      <div className="flex flex-col gap-1 md:col-span-2">
        <Note tone="warn">The patient has no active treatment journey. A doctor starts one from the patient's details in Register / search; then book this appointment.</Note>
        {error ? <Note tone="error">{error}</Note> : null}
      </div>
    ) : error ? (
      <Note tone="error">{error}</Note>
    ) : null
  return (
    <Select
      label="Journey"
      required={needs}
      value={items.some((j) => String(j.id) === value) ? value : ''}
      error={error}
      onChange={(e) => onChange(e.target.value)}
      options={[{ value: '', label: needs ? 'Choose the journey' : 'No journey' }, ...items.map((j) => ({ value: j.id, label: optionLabel(j) }))]}
    />
  )
}
