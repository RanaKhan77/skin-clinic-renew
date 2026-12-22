import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { addDays } from '../appointments/appointmentsApi'
import { useRequestId } from '../reception/idempotency'
import { keys, PERMISSION, type Journey, type JourneyOptions } from './journeysApi'

// Start a journey from the patient panel (PRD #62 req. 6, 21) and edit one (req. 20). The server checks every
// rule again and names the field it refused.

type Field = 'treatment_category_id' | 'treatment_id' | 'doctor_id' | 'start_date' | 'planned_sessions'
type Errors = Partial<Record<Field, string>>
const FIELDS: Field[] = ['treatment_category_id', 'treatment_id', 'doctor_id', 'start_date', 'planned_sessions']

/** ``consultation``: a journey started from a consultation (F-09; PRD #78 req. 5): the consultation names the patient,
 *  so the body has no patient and carries the consultation's ``version``. */
export type FormTarget =
  | { kind: 'start'; patientId: number }
  | { kind: 'edit'; journey: Journey }
  | { kind: 'consultation'; consultationId: number; version: number | null }

export function JourneyFormDialog({
  target,
  options,
  onClose,
  onDone,
}: {
  target: FormTarget
  options: JourneyOptions
  onClose: () => void
  /** Called with the server's answer after a save. */
  onDone: (result?: unknown) => void
}) {
  const { can } = useAuth()
  const queryClient = useQueryClient()
  const request = useRequestId()
  const edit = target.kind === 'edit' ? target.journey : null
  const ownOnly = !can(PERMISSION.viewAll)
  const [category, setCategory] = useState(edit ? String(edit.treatment_category_id) : '')
  const [treatment, setTreatment] = useState(edit?.treatment_id ? String(edit.treatment_id) : '')
  const [doctor, setDoctor] = useState(edit ? String(edit.doctor_id) : String(options.doctor_id ?? options.doctors[0]?.id ?? ''))
  const [startDate, setStartDate] = useState(edit ? edit.start_date : (options.today ?? ''))
  const [planned, setPlanned] = useState(edit?.planned_sessions ? String(edit.planned_sessions) : '')
  const [touched, setTouched] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState<string | null>(null)

  const treatments = options.treatments.filter((t) => String(t.treatment_category_id) === category)
  const fillTreatment = edit ? edit.treatment_id === null : true
  const treatmentRequired = options.require_treatment
  const latest = options.today ? addDays(options.today, options.max_future_start_days) : undefined

  const pick = (categoryId: string, treatmentId: string) => {
    setCategory(categoryId)
    setTreatment(treatmentId)
    if (touched) return
    const chosen = options.treatments.find((t) => String(t.id) === treatmentId)
    const fallback = options.categories.find((c) => String(c.id) === categoryId)
    const sessions = chosen?.default_sessions ?? fallback?.default_sessions ?? null
    setPlanned(sessions ? String(sessions) : '')
  }

  // The fields an edit changes; an edit that changes nothing is not sent (review #67 F4).
  const changes = edit
    ? {
        ...(Number(doctor) !== edit.doctor_id ? { doctor_id: Number(doctor) } : {}),
        ...(startDate !== edit.start_date ? { start_date: startDate } : {}),
        ...((planned ? Number(planned) : null) !== edit.planned_sessions ? { planned_sessions: planned ? Number(planned) : null } : {}),
        ...(treatment && edit.treatment_id === null ? { treatment_id: Number(treatment) } : {}),
      }
    : {}
  const [unchanged, setUnchanged] = useState(false)

  const save = useMutation({
    mutationFn: () => {
      if (target.kind === 'start' || target.kind === 'consultation') {
        const body = {
          ...(target.kind === 'start' ? { patient_id: target.patientId } : { version: target.version }),
          treatment_category_id: Number(category),
          ...(treatment ? { treatment_id: Number(treatment) } : {}),
          doctor_id: Number(doctor),
          start_date: startDate,
          ...(planned ? { planned_sessions: Number(planned) } : {}),
        }
        const path = target.kind === 'start' ? '/journeys' : `/consultations/${target.consultationId}/journeys/start`
        return api<unknown>(path, { json: body, idempotencyKey: request.idFor(body) })
      }
      return api<unknown>(`/journeys/${target.journey.id}`, { method: 'PATCH', json: { ...changes, version: target.journey.version } })
    },
    onSuccess: (result) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(result)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const field = FIELDS.find((f) => f === err.field)
      if (field) return setErrors({ [field]: err.message })
      if (err.code === 'stale_record') void queryClient.invalidateQueries({ queryKey: keys.all })
      setError(err.message)
    },
  })

  const submit = () => {
    setError(null)
    const found: Errors = {
      ...(!edit && !category ? { treatment_category_id: 'Choose the category.' } : {}),
      ...(fillTreatment && treatmentRequired && !treatment ? { treatment_id: 'Choose the treatment.' } : {}),
      ...(!doctor ? { doctor_id: 'Choose the doctor.' } : {}),
      ...(!startDate ? { start_date: 'Enter the start date.' } : {}),
    }
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const nothing = edit !== null && Object.keys(changes).length === 0
    setUnchanged(nothing)
    if (!nothing) save.mutate()
  }
  const title = edit ? 'Edit journey' : 'Start journey'
  return (
    <SidePanel
      title={title}
      wide
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            {edit ? 'Save journey' : 'Start journey'}
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? (
          <div className="md:col-span-2">
            <Note tone="error">{error}</Note>
          </div>
        ) : null}
        {unchanged ? (
          <div className="md:col-span-2">
            <Note tone="info">Nothing has changed.</Note>
          </div>
        ) : null}
        {edit ? (
          <div className="md:col-span-2">
            <Note tone="info">
              {edit.treatment_category}
              {edit.treatment ? ` · ${edit.treatment}` : ''}. The category and an existing treatment do not change; start a new journey for another treatment.
            </Note>
          </div>
        ) : (
          <Select
            label="Category"
            required
            value={category}
            error={errors.treatment_category_id}
            onChange={(e) => {
              pick(e.target.value, '')
              setErrors({})
            }}
            options={[{ value: '', label: 'Choose the category' }, ...options.categories.map((c) => ({ value: c.id, label: c.name }))]}
          />
        )}
        {fillTreatment ? (
          <Select
            label="Treatment"
            required={treatmentRequired}
            value={treatment}
            error={errors.treatment_id}
            disabled={!category}
            onChange={(e) => {
              pick(category, e.target.value)
              setErrors({})
            }}
            options={[{ value: '', label: category ? 'Choose the treatment' : 'Choose the category first' }, ...treatments.map((t) => ({ value: t.id, label: t.name }))]}
          />
        ) : null}
        <Select
          label="Doctor"
          required
          value={doctor}
          error={errors.doctor_id}
          disabled={ownOnly}
          hint={ownOnly ? 'Your own journeys only.' : undefined}
          onChange={(e) => setDoctor(e.target.value)}
          options={options.doctors.map((d) => ({ value: d.id, label: d.name }))}
        />
        <TextField
          label="Start date"
          type="date"
          required
          max={latest}
          value={startDate}
          error={errors.start_date}
          onChange={(e) => {
            setStartDate(e.target.value)
            setErrors({})
          }}
        />
        <TextField
          label="Planned sessions"
          type="number"
          min={1}
          max={999}
          hint="Leave empty when the treatment has no session plan."
          value={planned}
          error={errors.planned_sessions}
          onChange={(e) => {
            setTouched(true)
            setPlanned(e.target.value)
            setErrors({})
          }}
        />
      </form>
    </SidePanel>
  )
}
