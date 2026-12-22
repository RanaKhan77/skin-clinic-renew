import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { TextArea, TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { NOT_MISSED_TEXT } from '../appointments/appointmentsApi'
import { useRequestId } from '../reception/idempotency'
import { keys, NOT_OPEN_TEXT, useFollowUpOptions, who, type Call, type CallTarget } from './followupsApi'

// Log call (prototype action "logCall"): the outcome, the next call date and a note, in the side panel (#108: a form with
// several fields). The call is kept on a follow-up, a missed appointment or a journey with sessions not booked.

// --- Log call ------------------------------------------------------------------------------------------------------

const CALL_FIELD = { follow_up: 'follow_up_id', appointment: 'appointment_id', journey: 'journey_id' } as const

export function LogCallPanel({ target, onClose, onDone }: { target: CallTarget; onClose: () => void; onDone: (text: string) => void }) {
  const options = useFollowUpOptions()
  const title = `Call · ${who(target.patient)}`
  if (options.isPending)
    return (
      <SidePanel title={title} onClose={onClose}>
        <LoadingState label="Loading the call outcomes…" />
      </SidePanel>
    )
  if (options.isError)
    return (
      <SidePanel title={title} onClose={onClose}>
        <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
      </SidePanel>
    )
  return <CallForm title={title} target={target} outcomes={options.data.outcomes} today={options.data.today} onClose={onClose} onDone={onDone} />
}

function CallForm({
  title, target, outcomes, today, onClose, onDone,
}: {
  title: string
  target: CallTarget
  outcomes: { id: number; name: string }[]
  today: string | null
  onClose: () => void
  onDone: (text: string) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [outcome, setOutcome] = useState('')
  const [next, setNext] = useState('')
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState<{ outcome?: string; next?: string; note?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => {
      const body = {
        [CALL_FIELD[target.kind]]: target.id,
        outcome_id: Number(outcome),
        ...(next ? { next_call_on: next } : {}),
        ...(note.trim() ? { note: note.trim() } : {}),
      }
      return api<{ call: Call }>('/followups/calls', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Call saved for ${who(target.patient)}.`)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      if (err.code === 'follow_up_not_open' || err.code === 'appointment_not_missed') {
        // Booked, closed, rebooked meanwhile: say so and load the lists again.
        void queryClient.invalidateQueries({ queryKey: keys.all })
        return setError(err.code === 'follow_up_not_open' ? NOT_OPEN_TEXT : NOT_MISSED_TEXT)
      }
      if (err.field === 'outcome_id') return setErrors({ outcome: err.message })
      if (err.field === 'next_call_on') return setErrors({ next: err.message })
      if (err.field === 'note') return setErrors({ note: err.message })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    if (!outcome) return setErrors({ outcome: 'Choose the outcome of the call.' })
    setErrors({})
    save.mutate()
  }
  return (
    <SidePanel
      title={title}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save call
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
        <Select
          label="Outcome"
          required
          value={outcome}
          error={errors.outcome}
          onChange={(e) => {
            setOutcome(e.target.value)
            setErrors({})
          }}
          options={[{ value: '', label: 'Choose…' }, ...outcomes.map((o) => ({ value: o.id, label: o.name }))]}
        />
        <TextField
          label="Next call date"
          type="date"
          min={today ?? undefined}
          hint="Optional. The list can be ordered by this date."
          error={errors.next}
          value={next}
          onChange={(e) => {
            setNext(e.target.value)
            setErrors({})
          }}
        />
        <TextArea
          label="Note"
          maxLength={500}
          error={errors.note}
          value={note}
          onChange={(e) => {
            setNote(e.target.value)
            setErrors({})
          }}
        />
      </form>
    </SidePanel>
  )
}
