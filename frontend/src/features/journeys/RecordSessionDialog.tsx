import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Note } from '../../components/ui/Misc'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { keys } from './journeysApi'

/** Record a completed session that has no appointment (PRD #62 req. 22): its date, not after today. */
export function RecordSessionDialog({
  journeyId,
  today,
  onClose,
  onDone,
}: {
  journeyId: number
  /** Today on the branch's clock. */
  today: string | null
  onClose: () => void
  onDone: () => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [date, setDate] = useState(today ?? '')
  const [dateError, setDateError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const record = useMutation({
    mutationFn: () => {
      const body = { session_date: date }
      return api<unknown>(`/journeys/${journeyId}/sessions`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone()
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      if (err.field === 'session_date') return setDateError(err.message)
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    if (!date) return setDateError('Enter the date of the session.')
    setDateError(undefined)
    record.mutate()
  }
  return (
    <SidePanel
      title="Record a session"
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={record.isPending} onClick={submit}>
            Record session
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
        <Note tone="info">For a session that was done without an appointment. It shows as recorded without an appointment and counts once recorded.</Note>
        <TextField
          label="Session date"
          type="date"
          required
          max={today ?? undefined}
          value={date}
          error={dateError}
          onChange={(e) => {
            setDate(e.target.value)
            setDateError(undefined)
          }}
        />
      </form>
    </SidePanel>
  )
}
