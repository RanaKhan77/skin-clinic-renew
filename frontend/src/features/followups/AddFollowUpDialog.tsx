import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { TextArea, TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { JourneyField } from '../appointments/JourneyField'
import { ExistingPatient } from '../appointments/PatientPicker'
import { useRequestId } from '../reception/idempotency'
import type { PatientRef } from '../reception/receptionApi'
import { keys, useFollowUpOptions, type FollowUp } from './followupsApi'

// Add follow-up (prototype action "fuAdd"; REQ-FUP-002): the patient, an Active treatment journey (needed while journeys
// are on), what it is for, the due date and an optional note. From the journey page the patient and the journey are
// fixed. The server checks every rule again and names the field in a refusal.

/** The patient and journey a follow-up is added for from the journey page. */
export type FixedTarget = { patientId: number; patientName: string | null; journeyId: number; journeyLabel: string }

type Errors = { patient?: string; journey?: string; purpose?: string; due?: string; note?: string }

export function AddFollowUpDialog({ fixed, onClose, onDone }: { fixed?: FixedTarget; onClose: () => void; onDone: (text: string) => void }) {
  const options = useFollowUpOptions()
  if (options.isPending)
    return (
      <SidePanel title="Add follow-up" onClose={onClose}>
        <LoadingState label="Loading the form…" />
      </SidePanel>
    )
  if (options.isError)
    return (
      <SidePanel title="Add follow-up" onClose={onClose}>
        <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
      </SidePanel>
    )
  return <AddForm fixed={fixed} today={options.data.today} journeysOn={options.data.journeys_enabled} onClose={onClose} onDone={onDone} />
}

function AddForm({
  fixed, today, journeysOn, onClose, onDone,
}: {
  fixed?: FixedTarget
  today: string | null
  journeysOn: boolean
  onClose: () => void
  onDone: (text: string) => void
}) {
  const { branch } = useAuth()
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [chosen, setChosen] = useState<PatientRef | null>(null)
  const [journeyId, setJourneyId] = useState('')
  const [purpose, setPurpose] = useState('')
  const [due, setDue] = useState('')
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState<string | null>(null)
  const patientId = fixed?.patientId ?? chosen?.id ?? null
  const patientName = fixed ? fixed.patientName : (chosen?.full_name ?? null)
  const askJourney = !fixed && journeysOn && chosen !== null && branch !== null

  const add = useMutation({
    mutationFn: () => {
      const body = {
        patient_id: patientId,
        ...(fixed ? { journey_id: fixed.journeyId } : journeyId ? { journey_id: Number(journeyId) } : {}),
        purpose: purpose.trim(),
        due_on: due,
        ...(note.trim() ? { note: note.trim() } : {}),
      }
      return api<{ follow_up: FollowUp }>('/followups', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Follow-up added for ${patientName ?? 'the patient'}.`)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const field = err.field ?? ''
      if (field === 'patient_id') return setErrors({ patient: err.message })
      if (field === 'journey_id' || err.code === 'journey_required') return setErrors({ journey: err.message })
      if (field === 'purpose') return setErrors({ purpose: err.message })
      if (field === 'due_on') return setErrors({ due: err.message })
      if (field === 'note') return setErrors({ note: err.message })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    const found: Errors = {}
    if (patientId === null) found.patient = 'Choose a patient.'
    if (askJourney && !journeyId) found.journey = 'Choose the treatment journey this follow-up is for.'
    if (!purpose.trim()) found.purpose = 'Enter what the follow-up is for.'
    if (!due) found.due = 'Enter the due date.'
    setErrors(found)
    if (Object.keys(found).length === 0) add.mutate()
  }
  const change = (apply: () => void) => {
    apply()
    setErrors({})
  }
  return (
    <SidePanel
      title="Add follow-up"
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={add.isPending} onClick={submit}>
            Add follow-up
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        {fixed ? (
          <Note tone="info">
            Follow-up for <b>{fixed.patientName ?? 'the patient'}</b> · {fixed.journeyLabel}
          </Note>
        ) : (
          <ExistingPatient
            chosen={chosen}
            error={errors.patient}
            onChoose={(p) =>
              change(() => {
                setChosen(p)
                setJourneyId('')
              })
            }
          />
        )}
        {askJourney && chosen && branch ? (
          <JourneyField
            patientId={chosen.id}
            branchId={branch.id}
            needs
            value={journeyId}
            error={errors.journey}
            onChange={(v) => change(() => setJourneyId(v))}
          />
        ) : null}
        <TextField
          label="What it is for"
          required
          maxLength={200}
          hint="For example: review in 2 weeks, or call about the laser package."
          error={errors.purpose}
          value={purpose}
          onChange={(e) => change(() => setPurpose(e.target.value))}
        />
        <TextField
          label="Due on"
          type="date"
          required
          min={today ?? undefined}
          error={errors.due}
          value={due}
          onChange={(e) => change(() => setDue(e.target.value))}
        />
        <TextArea label="Note" maxLength={500} error={errors.note} value={note} onChange={(e) => change(() => setNote(e.target.value))} />
      </form>
    </SidePanel>
  )
}
