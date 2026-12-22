import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { useRequestId } from '../reception/idempotency'
import { EMPTY_PATIENT, patientFieldOf, toBody, type PatientErrors, type PatientField, type PatientValues } from '../reception/patientValues'
import { duplicatesOf, keys as receptionKeys, type DuplicateRow, type PatientRef, type Slip } from '../reception/receptionApi'
import { ComingAppointments } from '../followups/ComingAppointments'
import { keys as followUpKeys, NOT_OPEN_TEXT } from '../followups/followupsApi'
import { keys, NOT_MISSED_TEXT, PERMISSION, slotFieldOf, useApptOptions, type Appointment, type ApptOptions } from './appointmentsApi'
import { JOURNEY_REQUIRED_TEXT, JourneyField } from './JourneyField'
import { useActiveJourneys } from '../journeys/journeysApi'
import { ExistingPatient, NewPatient, type PatientMode } from './PatientPicker'
import { OverbookWarning, SlotFields, type SlotErrors } from './SlotFields'

// The booking dialog (prototype action "book"; PRD #55 req. 5, 11, 13, 17; tech spec D1 to D9):
// patient (found or new), type, location, doctor, date, time, source and a note. Book, or Book and
// arrive for a walk-in today. A slot that is taken answers "Slot taken"; where overbooking is
// allowed the server says so and the dialog asks before sending the extra patient.

/** What a slot, a missed appointment or the screen already knows when the dialog opens. */
export type BookPrefill = {
  branchId?: number
  doctorId?: number
  date?: string
  time?: string
  typeId?: number
  /** Rebook: the missed appointment's journey. */
  journeyId?: number
  /** Rebook: the patient is the missed appointment's and the booking is linked to it. */
  rebook?: { appointmentId: number; patient: PatientRef }
  /** Book a session of a journey (Sessions not booked): the patient is fixed, and a session type is chosen. */
  patient?: PatientRef
  preferSession?: boolean
  /** Book from a follow-up (F-16): the patient, branch and journey are the follow-up's, and the booking goes through it. */
  followUp?: { id: number; version: number; patient: PatientRef; what: string }
}

type Values = { branchId: string; doctorId: string; date: string; time: string; typeId: string; journeyId: string; source: string | null; note: string }
type Errors = SlotErrors & { patient?: string; appointment_type_id?: string; journey?: string; source?: string; note?: string }

export function BookingDialog({
  prefill,
  onClose,
  onBooked,
  onSlip,
}: {
  prefill: BookPrefill
  onClose: () => void
  /** The booking was saved: the screen shows this text. */
  onBooked: (text: string) => void
  /** Book and arrive opened a visit: the screen shows its OP slip. */
  onSlip: (slip: Slip) => void
}) {
  const options = useApptOptions()
  if (options.isPending)
    return (
      <SidePanel title="Book appointment" onClose={onClose}>
        <LoadingState label="Loading the choices…" />
      </SidePanel>
    )
  if (options.isError)
    return (
      <SidePanel title="Book appointment" onClose={onClose}>
        <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
      </SidePanel>
    )
  return <BookingForm options={options.data} prefill={prefill} onClose={onClose} onBooked={onBooked} onSlip={onSlip} />
}

function BookingForm({
  options,
  prefill,
  onClose,
  onBooked,
  onSlip,
}: {
  options: ApptOptions
  prefill: BookPrefill
  onClose: () => void
  onBooked: (text: string) => void
  onSlip: (slip: Slip) => void
}) {
  const { can } = useAuth()
  const queryClient = useQueryClient()
  const request = useRequestId()
  const today = options.today ?? ''
  const [values, setValues] = useState<Values>({
    branchId: String(prefill.branchId ?? options.active_branch_id ?? options.branches[0]?.id ?? ''),
    doctorId: prefill.doctorId ? String(prefill.doctorId) : '',
    date: prefill.date ?? today,
    time: prefill.time ?? '',
    typeId: String(
      prefill.typeId ??
        (prefill.preferSession ? options.appointment_types.find((t) => t.counts_as_session)?.id : undefined) ??
        options.default_appointment_type_id ??
        '',
    ),
    journeyId: prefill.journeyId ? String(prefill.journeyId) : '',
    source: null,
    note: '',
  })
  const [mode, setMode] = useState<PatientMode>('existing')
  const [chosen, setChosen] = useState<PatientRef | null>(null)
  const [fresh, setFresh] = useState<PatientValues>(EMPTY_PATIENT)
  const [freshErrors, setFreshErrors] = useState<PatientErrors>({})
  const [duplicates, setDuplicates] = useState<DuplicateRow[] | null>(null)
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState<string | null>(null)
  const [warn, setWarn] = useState(false)
  // Book and arrive asked for the warned slot: the confirmation books and arrives (Verify R14).
  const [warnArrive, setWarnArrive] = useState(false)

  const branch = options.branches.find((b) => String(b.id) === values.branchId)
  const followUp = prefill.followUp
  // A fixed patient: the follow-up's, the missed appointment's or the journey's; no search and no new patient.
  const fixed = followUp?.patient ?? prefill.rebook?.patient ?? prefill.patient
  const patient = fixed ?? (mode === 'existing' ? chosen : null)
  const source = values.source ?? (values.date === today ? 'walk_in' : 'phone')
  const arriveHere = !followUp && values.date === today && Number(values.branchId) === options.active_branch_id
  const canRegister = can(PERMISSION.register) && !fixed
  // The Journey field (F-10, AC-APT-03): for a chosen patient, while journeys are on at the booking's branch.
  const showJourney = !followUp && patient !== null && branch?.journeys_enabled === true
  const needsJourney = options.appointment_types.find((t) => String(t.id) === values.typeId)?.needs_journey === true
  // A follow-up without a journey books with none (the server takes the follow-up's own): a type that needs one is refused, so say so first.
  const noJourneyHere = followUp !== undefined && prefill.journeyId === undefined && branch?.journeys_enabled === true && needsJourney
  // Only a journey in the loaded Active list is sent: a pre-filled one (a rebook) may have been closed meanwhile.
  const active = useActiveJourneys(showJourney && patient ? patient.id : null, Number(values.branchId))
  const journeyId = active.data?.items.some((j) => String(j.id) === values.journeyId) ? values.journeyId : ''

  const change = (patch: Partial<Values>) => {
    setValues((v) => ({ ...v, ...patch }))
    setErrors({})
    setWarn(false)
  }
  const changeFresh = (field: PatientField, value: string) => {
    setFresh((v) => ({ ...v, [field]: value }))
    setFreshErrors((e) => ({ ...e, [field]: undefined }))
    setDuplicates(null)
  }

  const book = useMutation({
    mutationFn: (how: { overbook: boolean; confirmNew: boolean; arrive: boolean }) => {
      if (followUp) {
        // The follow-up books through F-08's booking in one step; the server takes the patient, the branch and the journey from it.
        const body = {
          version: followUp.version,
          doctor_id: values.doctorId ? Number(values.doctorId) : undefined,
          appointment_type_id: values.typeId ? Number(values.typeId) : undefined,
          date: values.date || undefined,
          start_time: values.time || undefined,
          source,
          ...(values.note.trim() ? { note: values.note.trim() } : {}),
          ...(how.overbook ? { overbook: true } : {}),
        }
        return api<{ appointment: Appointment; slip: Slip | null; patient: { full_name: string } | null }>(`/followups/${followUp.id}/book`, {
          json: body,
          idempotencyKey: request.idFor(body),
        })
      }
      const body = {
        branch_id: Number(values.branchId),
        ...(patient ? { patient_id: patient.id } : { new_patient: { ...toBody(fresh), ...(how.confirmNew ? { confirm_new: true } : {}) } }),
        doctor_id: values.doctorId ? Number(values.doctorId) : undefined,
        appointment_type_id: values.typeId ? Number(values.typeId) : undefined,
        date: values.date || undefined,
        start_time: values.time || undefined,
        source,
        ...(values.note.trim() ? { note: values.note.trim() } : {}),
        ...(how.overbook ? { overbook: true } : {}),
        ...(how.arrive ? { arrive: true } : {}),
        ...(prefill.rebook ? { rebooked_from_id: prefill.rebook.appointmentId } : {}),
        ...(showJourney && journeyId ? { journey_id: Number(journeyId) } : {}),
      }
      return api<{ appointment: Appointment; slip: Slip | null; patient: { full_name: string } | null }>('/appointments', {
        json: body,
        idempotencyKey: request.idFor(body),
      })
    },
    onSuccess: (out) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      void queryClient.invalidateQueries({ queryKey: followUpKeys.all })
      void queryClient.invalidateQueries({ queryKey: ['journeys'] })
      if (out.patient) void queryClient.invalidateQueries({ queryKey: receptionKeys.all })
      const a = out.appointment
      onBooked(`${out.patient?.full_name ?? fixed?.full_name ?? a.patient_name ?? 'The patient'} booked for ${formatDate(a.local_date)} at ${a.start}.`)
      if (out.slip) onSlip(out.slip)
    },
    onError: (err, how) => {
      setWarn(false)
      if (!(err instanceof ApiError)) return setError(String(err))
      const found = duplicatesOf(err)
      if (found) return setDuplicates(found)
      if (err.code === 'appointment_not_missed') {
        // The missed appointment was rebooked or closed meanwhile (Verify R11).
        void queryClient.invalidateQueries({ queryKey: keys.all })
        return setError(NOT_MISSED_TEXT)
      }
      if (err.code === 'follow_up_not_open') {
        // Booked, closed or finished by someone else meanwhile: say so and load the lists again.
        void queryClient.invalidateQueries({ queryKey: followUpKeys.all })
        return setError(NOT_OPEN_TEXT)
      }
      if (err.code === 'stale_record') {
        void queryClient.invalidateQueries({ queryKey: followUpKeys.all })
        return setError(err.message)
      }
      if (err.code === 'slot_taken') {
        void queryClient.invalidateQueries({ queryKey: ['appointments', 'slots'] })
        if (err.details?.can_overbook === true) {
          setWarnArrive(how.arrive)
          return setWarn(true)
        }
        return setErrors({ start_time: err.message })
      }
      const field = err.field ?? ''
      if (field.startsWith('new_patient.')) {
        const name = patientFieldOf(field.slice('new_patient.'.length))
        if (name) return setFreshErrors({ [name]: err.message })
      }
      const slot = slotFieldOf(field)
      if (slot) return setErrors({ [slot]: err.message })
      if (field === 'appointment_type_id' || field === 'source' || field === 'note') return setErrors({ [field]: err.message })
      if (field === 'patient_id') return setErrors({ patient: err.message })
      if (field === 'journey_id') return setErrors({ journey: err.message })
      setError(err.message)
    },
  })

  const submit = (how: { overbook?: boolean; confirmNew?: boolean; arrive?: boolean }) => {
    setErrors({})
    setFreshErrors({})
    setError(null)
    if (mode === 'existing' && !patient) return setErrors({ patient: 'Choose a patient.' })
    if (showJourney && needsJourney && !journeyId) return setErrors({ journey: JOURNEY_REQUIRED_TEXT })
    if (!how.confirmNew) setDuplicates(null)
    book.mutate({ overbook: how.overbook ?? false, confirmNew: how.confirmNew ?? false, arrive: how.arrive ?? false })
  }

  const footer = warn ? (
    <>
      <Button onClick={() => setWarn(false)}>Back</Button>
      <Button variant="primary" busy={book.isPending} onClick={() => submit({ overbook: true, arrive: warnArrive })}>
        {warnArrive ? 'Book one more patient and arrive' : 'Book one more patient'}
      </Button>
    </>
  ) : (
    <>
      <PanelCancel>Cancel</PanelCancel>
      {arriveHere ? (
        <Button busy={book.isPending} onClick={() => submit({ arrive: true })}>
          Book and arrive
        </Button>
      ) : null}
      <Button variant="primary" busy={book.isPending} onClick={() => submit({})}>
        Book
      </Button>
    </>
  )

  return (
    <SidePanel title="Book appointment" wide onClose={onClose} footer={footer}>
      <form
        noValidate
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit({})
        }}
      >
        {error ? (
          <div className="md:col-span-2">
            <Note tone="error">{error}</Note>
          </div>
        ) : null}
        <div className="flex flex-col gap-3 md:col-span-2">
          {followUp ? (
            <Note tone="info">
              Follow-up for <b>{followUp.patient.full_name}</b> · {followUp.patient.patient_number}: {followUp.what}
            </Note>
          ) : prefill.rebook ? (
            <Note tone="info">
              Rebooking <b>{prefill.rebook.patient.full_name}</b> · {prefill.rebook.patient.patient_number}
            </Note>
          ) : prefill.patient ? (
            <Note tone="info">
              Booking for <b>{prefill.patient.full_name}</b> · {prefill.patient.patient_number}
            </Note>
          ) : (
            <>
              {canRegister ? (
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant={mode === 'existing' ? 'primary' : 'default'} aria-pressed={mode === 'existing'} onClick={() => setMode('existing')}>
                    Existing patient
                  </Button>
                  <Button size="sm" variant={mode === 'new' ? 'primary' : 'default'} aria-pressed={mode === 'new'} onClick={() => setMode('new')}>
                    New patient
                  </Button>
                </div>
              ) : null}
              {mode === 'existing' ? (
                <ExistingPatient chosen={chosen} error={errors.patient} onChoose={(p) => { setChosen(p); setErrors({}); setValues((v) => ({ ...v, journeyId: '' })) }} />
              ) : (
                <NewPatient
                  values={fresh}
                  errors={freshErrors}
                  duplicates={duplicates}
                  onChange={changeFresh}
                  confirm={
                    <Button size="sm" busy={book.isPending} onClick={() => submit({ confirmNew: true })}>
                      Different person: save as new
                    </Button>
                  }
                />
              )}
            </>
          )}
        </div>
        <Select
          label="Type"
          value={values.typeId}
          error={errors.appointment_type_id}
          onChange={(e) => change({ typeId: e.target.value })}
          options={options.appointment_types.map((t) => ({ value: t.id, label: t.name }))}
        />
        {followUp ? null : (
          <Select
            label="Location"
            value={values.branchId}
            onChange={(e) => change({ branchId: e.target.value, doctorId: '', time: '', journeyId: '' })}
            options={options.branches.map((b) => ({ value: b.id, label: b.name }))}
          />
        )}
        <SlotFields
          branchId={Number(values.branchId)}
          doctors={branch?.doctors ?? []}
          values={{ doctorId: values.doctorId, date: values.date, time: values.time }}
          errors={errors}
          canOverbook={options.can_overbook}
          onChange={(patch) => change(patch)}
        />
        {noJourneyHere ? (
          <div className="md:col-span-2">
            <Note tone="warn">This follow-up has no treatment journey, and this type needs one. Choose a type that does not need a journey, or close this follow-up and add a new one on the patient's journey.</Note>
          </div>
        ) : null}
        {followUp ? (
          <div className="md:col-span-2">
            <ComingAppointments patientId={followUp.patient.id} />
          </div>
        ) : null}
        <Select
          label="Source"
          value={source}
          error={errors.source}
          onChange={(e) => change({ source: e.target.value })}
          options={options.sources.map((s) => ({ value: s.value, label: s.label }))}
        />
        {showJourney && patient ? (
          <JourneyField
            patientId={patient.id}
            branchId={Number(values.branchId)}
            needs={needsJourney}
            value={journeyId}
            error={errors.journey}
            onChange={(journeyId) => change({ journeyId })}
          />
        ) : null}
        <TextField label="Note" maxLength={500} value={values.note} error={errors.note} onChange={(e) => change({ note: e.target.value })} />
        {warn ? (
          <div className="md:col-span-2">
            <OverbookWarning />
          </div>
        ) : null}
        <div className="md:col-span-2">
          <Hint>Past times and taken slots cannot be booked. Book and arrive is for a walk-in today.</Hint>
        </div>
      </form>
    </SidePanel>
  )
}
