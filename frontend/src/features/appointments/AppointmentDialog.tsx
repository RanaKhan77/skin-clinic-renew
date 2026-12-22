import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Detail, DetailList } from '../../components/ui/Detail'
import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate, formatDateTime } from '../../lib/format'
import { useRequestId } from '../reception/idempotency'
import type { Slip } from '../reception/receptionApi'
import {
  keys, PERMISSION, slotFieldOf, STATUS_TONE, statusLabel, useApptOptions, useDetails,
  type ApptEvent, type Appointment, type ApptOptions,
} from './appointmentsApi'
import { JOURNEY_REQUIRED_TEXT, JourneyField } from './JourneyField'
import { OverbookWarning, SlotFields, type SlotErrors } from './SlotFields'

// The appointment dialog (prototype action "apptMenu"; PRD #55 req. 6 to 9, 12; tech spec D7, D8):
// the details and the history, and, while the appointment is Scheduled and the user may manage
// appointments, Reschedule (optional reason), Cancel (reason required) and Mark arrived, which opens
// the visit and shows the OP slip.

export type AppointmentMode = 'view' | 'reschedule' | 'cancel'

const STALE_TEXT = 'This appointment was changed by someone else. It has been loaded again: check it and try again.'

const EVENT_LABEL: Record<string, string> = {
  booked: 'Booked',
  rescheduled: 'Rescheduled',
  cancelled: 'Cancelled',
  arrived: 'Arrived',
  missed: 'Marked missed',
  missed_closed: 'Closed without rebooking',
}

function eventLine(e: ApptEvent): string {
  const to = e.to_date && e.to_start ? `${formatDate(e.to_date)} ${e.to_start}` : null
  const from = e.from_date && e.from_start ? `${formatDate(e.from_date)} ${e.from_start}` : null
  const parts: string[] = []
  if (e.kind === 'rescheduled' && from && to) parts.push(`from ${from} to ${to}`)
  else if (e.kind === 'booked' && to) parts.push(`for ${to}`)
  if (e.kind === 'rescheduled' && e.to_doctor && e.to_doctor !== e.from_doctor) parts.push(`with ${e.to_doctor}`)
  if (e.kind === 'booked' && e.to_doctor) parts.push(`with ${e.to_doctor}`)
  if (e.overbooked) parts.push('as an extra patient')
  return parts.join(' · ')
}

export function AppointmentDialog({
  appointment,
  initialMode = 'view',
  onClose,
  onDone,
  onSlip,
}: {
  /** The row the user opened: it names the dialog while the details load. */
  appointment: Appointment
  initialMode?: AppointmentMode
  onClose: () => void
  onDone: (text: string) => void
  onSlip: (slip: Slip) => void
}) {
  const details = useDetails(appointment.id)
  const options = useApptOptions()
  const title = `${appointment.patient_name ?? 'Appointment'} · ${appointment.start}`
  if (details.isPending || options.isPending)
    return (
      <SidePanel title={title} onClose={onClose}>
        <LoadingState label="Loading the appointment…" />
      </SidePanel>
    )
  if (details.isError || options.isError)
    return (
      <SidePanel title={title} onClose={onClose}>
        <ErrorState
          message={(details.error ?? options.error)?.message}
          onRetry={() => {
            if (details.isError) void details.refetch()
            if (options.isError) void options.refetch()
          }}
        />
      </SidePanel>
    )
  return (
    <Body
      title={title}
      current={details.data.appointment}
      events={details.data.events}
      options={options.data}
      initialMode={initialMode}
      onClose={onClose}
      onDone={onDone}
      onSlip={onSlip}
    />
  )
}

function Body({
  title, current, events, options, initialMode, onClose, onDone, onSlip,
}: {
  title: string
  current: Appointment
  events: ApptEvent[]
  options: ApptOptions
  initialMode: AppointmentMode
  onClose: () => void
  onDone: (text: string) => void
  onSlip: (slip: Slip) => void
}) {
  const { can } = useAuth()
  const queryClient = useQueryClient()
  const request = useRequestId()
  const actionable = can(PERMISSION.manage) && current.status === 'scheduled'
  const [mode, setMode] = useState<AppointmentMode>(actionable ? initialMode : 'view')
  const [error, setError] = useState<string | null>(null)
  const [warn, setWarn] = useState(false)
  const [slot, setSlot] = useState({ doctorId: String(current.doctor_id), date: current.local_date, time: current.start })
  const [slotErrors, setSlotErrors] = useState<SlotErrors>({})
  const [why, setWhy] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [journeyId, setJourneyId] = useState('')
  const [journeyError, setJourneyError] = useState<string | undefined>()
  const branch = options.branches.find((b) => b.id === current.branch_id)
  // F-10 (AC-APT-03): moving an appointment of a type that needs a journey, saved before F-10 without one,
  // asks for an Active journey of the patient; a linked appointment keeps its link.
  const needsJourney = options.appointment_types.find((t) => t.id === current.appointment_type_id)?.needs_journey === true
  const askJourney = current.journey_id === null && needsJourney && branch?.journeys_enabled === true && current.patient_id !== null

  const refresh = () => void queryClient.invalidateQueries({ queryKey: keys.all })
  // Passed its cut-off meanwhile (409 appointment_missed): say so and load the day and this
  // appointment again, which now shows it Missed (Verify R11).
  const missed = (err: unknown): boolean => {
    if (!(err instanceof ApiError) || err.code !== 'appointment_missed') return false
    setWarn(false)
    setMode('view')
    setError(err.message)
    refresh()
    return true
  }
  // Changed by someone else (409 stale_record): load the appointment again and keep the form, so a
  // retry sends the new version (Verify R12).
  const stale = (err: unknown): boolean => {
    if (!(err instanceof ApiError) || err.code !== 'stale_record') return false
    setWarn(false)
    setError(STALE_TEXT)
    refresh()
    return true
  }

  const move = useMutation({
    mutationFn: (overbook: boolean) => {
      const body = {
        doctor_id: Number(slot.doctorId),
        date: slot.date,
        start_time: slot.time || undefined,
        ...(why.trim() ? { reason: why.trim() } : {}),
        ...(overbook ? { overbook: true } : {}),
        ...(askJourney && journeyId ? { journey_id: Number(journeyId) } : {}),
        version: current.version,
      }
      return api<{ appointment: Appointment }>(`/appointments/${current.id}/reschedule`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (out) => {
      request.forget()
      refresh()
      onDone(`Appointment moved to ${formatDate(out.appointment.local_date)} at ${out.appointment.start}.`)
    },
    onError: (err) => {
      setWarn(false)
      if (missed(err) || stale(err)) return
      if (!(err instanceof ApiError)) return setError(String(err))
      if (err.code === 'slot_taken') {
        void queryClient.invalidateQueries({ queryKey: ['appointments', 'slots'] })
        if (err.details?.can_overbook === true) return setWarn(true)
        return setSlotErrors({ start_time: err.message })
      }
      if (err.field === 'journey_id') return setJourneyError(err.message)
      const field = slotFieldOf(err.field)
      if (field) return setSlotErrors({ [field]: err.message })
      setError(err.message)
    },
  })

  const cancel = useMutation({
    mutationFn: () => {
      const body = { reason: why.trim(), version: current.version }
      return api<{ appointment: Appointment }>(`/appointments/${current.id}/cancel`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      refresh()
      onDone('Appointment cancelled.')
    },
    onError: (err) => {
      if (missed(err) || stale(err)) return
      if (err instanceof ApiError && err.field === 'reason') return setReasonError(err.message)
      setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const arrive = useMutation({
    mutationFn: () => {
      const body = { version: current.version }
      return api<{ slip: Slip }>(`/appointments/${current.id}/arrive`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (out) => {
      request.forget()
      refresh()
      onClose()
      onSlip(out.slip)
    },
    onError: (err) => {
      if (missed(err) || stale(err)) return
      setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const reset = () => {
    setMode('view')
    setError(null)
    setWarn(false)
    setSlotErrors({})
    setReasonError(undefined)
    setJourneyError(undefined)
    setWhy('')
  }
  const submitCancel = () => {
    setError(null)
    if (!why.trim()) return setReasonError('Enter the reason for cancelling.')
    setReasonError(undefined)
    cancel.mutate()
  }
  const submitMove = (overbook: boolean) => {
    setError(null)
    setSlotErrors({})
    setJourneyError(undefined)
    if (askJourney && !journeyId) return setJourneyError(JOURNEY_REQUIRED_TEXT)
    move.mutate(overbook)
  }

  let footer
  if (mode === 'reschedule')
    footer = warn ? (
      <>
        <Button onClick={() => setWarn(false)}>Back</Button>
        <Button variant="primary" busy={move.isPending} onClick={() => submitMove(true)}>
          Move as one more patient
        </Button>
      </>
    ) : (
      <>
        <Button onClick={reset}>Back</Button>
        <Button variant="primary" busy={move.isPending} onClick={() => submitMove(false)}>
          Move appointment
        </Button>
      </>
    )
  else if (mode === 'cancel')
    footer = (
      <>
        <Button onClick={reset}>Back</Button>
        <Button variant="danger" busy={cancel.isPending} onClick={submitCancel}>
          Cancel this appointment
        </Button>
      </>
    )
  else
    footer = (
      <>
        <PanelCancel>Done</PanelCancel>
        {actionable ? (
          <>
            <Button variant="danger" onClick={() => setMode('cancel')}>
              Cancel appointment
            </Button>
            <Button onClick={() => setMode('reschedule')}>Reschedule</Button>
            <Button variant="primary" busy={arrive.isPending} onClick={() => arrive.mutate()}>
              Mark arrived
            </Button>
          </>
        ) : null}
      </>
    )

  return (
    <SidePanel title={title} wide onClose={onClose} footer={footer}>
      <div className="flex flex-col gap-4">
        {error ? <Note tone="error">{error}</Note> : null}
        {current.clash ? (
          <Note tone="warn">
            Needs attention: this appointment falls on {current.clash.kind === 'holiday' ? `a clinic holiday${current.clash.name ? ` (${current.clash.name})` : ''}` : "the doctor's leave"}. Reschedule or cancel it.
          </Note>
        ) : null}
        <DetailList>
          <Detail label="Patient">
            {current.patient_name ? `${current.patient_name} · ${current.patient_number}` : null}
            {current.patient_id ? (
              <>
                {' '}
                <Link to="/reception/register">Find in Register / search</Link>
              </>
            ) : null}
          </Detail>
          <Detail label="Status">
            <Badge tone={STATUS_TONE[current.status] ?? 'grey'}>{statusLabel(current.status)}</Badge>
            {current.overbooked ? <Badge tone="blue">Overbooked</Badge> : null}
          </Detail>
          <Detail label="Type">{current.appointment_type}</Detail>
          {current.follow_up_id ? (
            <Detail label="Booked from">
              <FollowUpMark followUpId={current.follow_up_id} />
            </Detail>
          ) : null}
          {current.journey ? <Detail label="Journey">{current.journey.label}</Detail> : null}
          <Detail label="Doctor">{current.doctor}</Detail>
          <Detail label="When">{`${formatDate(current.local_date)} · ${current.start} to ${current.end}`}</Detail>
          <Detail label="Source">{options.sources.find((s) => s.value === current.source)?.label ?? current.source}</Detail>
          <Detail label="Note" wide>
            {current.note}
          </Detail>
        </DetailList>
        {current.status === 'missed' && can(PERMISSION.manage) ? <Hint>This appointment was missed. Rebook or close it from the Missed tab.</Hint> : null}
        {mode === 'reschedule' ? (
          <div className="grid gap-4 md:grid-cols-2">
            <SlotFields
              branchId={current.branch_id}
              doctors={branch?.doctors ?? [{ id: current.doctor_id, name: current.doctor ?? '' }]}
              values={slot}
              errors={slotErrors}
              ownId={current.id}
              canOverbook={options.can_overbook}
              onChange={(patch) => {
                setSlot((s) => ({ ...s, ...patch }))
                setSlotErrors({})
                setWarn(false)
              }}
            />
            {askJourney ? (
              <JourneyField patientId={current.patient_id!} branchId={current.branch_id} needs value={journeyId} error={journeyError} onChange={(v) => { setJourneyId(v); setJourneyError(undefined) }} />
            ) : null}
            {current.journey ? (
              <div className="md:col-span-2">
                <Hint>Moving keeps the link to this journey.</Hint>
              </div>
            ) : null}
            <TextField label="Reason (optional)" className="md:col-span-2" maxLength={200} value={why} onChange={(e) => setWhy(e.target.value)} />
            {warn ? (
              <div className="md:col-span-2">
                <OverbookWarning />
              </div>
            ) : null}
          </div>
        ) : null}
        {mode === 'cancel' ? (
          <TextField
            label="Reason"
            required
            maxLength={200}
            hint="Why the appointment is cancelled. It stays in the history."
            error={reasonError}
            value={why}
            onChange={(e) => {
              setWhy(e.target.value)
              setReasonError(undefined)
            }}
          />
        ) : null}
        <section aria-labelledby="appointment-history">
          <h3 id="appointment-history" className="mb-2">
            History
          </h3>
          <ul aria-label="Appointment history" className="m-0 flex list-none flex-col gap-2 p-0">
            {events.map((e) => (
              <li key={e.id}>
                <b>{EVENT_LABEL[e.kind] ?? e.kind}</b> · {formatDateTime(e.at)} · {e.user ?? 'System'}
                {eventLine(e) ? <Hint>{eventLine(e)}</Hint> : null}
                {e.reason ? (
                  <Hint>
                    Reason: <b>{e.reason}</b>
                  </Hint>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </SidePanel>
  )
}
