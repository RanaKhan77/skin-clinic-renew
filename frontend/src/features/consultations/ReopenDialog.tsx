import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { Hint, Note } from '../../components/ui/Misc'
import { TextArea } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { errorText, keys } from './consultationsApi'

const REASON_MAX = 500

/** Reopen a submitted consultation with a reason (BR-CON-018): the consultation becomes a draft again, the next submit
 *  makes the next version and every earlier version stays readable. The server checks who may. */
export function ReopenDialog({ consultationId, version, onClose, onDone }: { consultationId: number; version: number; onClose: () => void; onDone: () => void }) {
  const client = useQueryClient()
  const request = useRequestId()
  const [reason, setReason] = useState('')
  const [fieldError, setFieldError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const reopen = useMutation({
    mutationFn: (text: string) => {
      const body = { version, reason: text }
      return api<unknown>(`/consultations/${consultationId}/reopen`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: async () => {
      request.forget()
      await client.invalidateQueries({ queryKey: keys.all })
      onDone()
    },
    onError: (err) => {
      if (err instanceof ApiError && err.field === 'reason') return setFieldError(err.message)
      setError(errorText(err))
    },
  })
  const submit = () => {
    setError(null)
    if (reason.trim() === '') return setFieldError('Enter the reason for reopening.')
    setFieldError(undefined)
    reopen.mutate(reason.trim())
  }
  return (
    <Dialog
      title="Reopen consultation"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={reopen.isPending} onClick={submit}>
            Reopen consultation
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
        <Hint>The case sheet can then be changed. Submitting it again makes the next version; the reason is kept with that version.</Hint>
        <TextArea label="Reason" required maxLength={REASON_MAX} value={reason} error={fieldError} onChange={(e) => setReason(e.target.value)} />
      </form>
    </Dialog>
  )
}
