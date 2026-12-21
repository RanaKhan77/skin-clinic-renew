import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { Note } from '../../components/ui/Misc'
import { TextArea } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { keys, type Invoice } from './pharmacyApi'

/** Cancel a saved supplier invoice with a reason (decision 1: cancel and enter it again; never edit). The server refuses
 *  while a payment or a return applies, or once stock from it has gone out. */
export function CancelInvoiceDialog({ invoice, onClose, onDone }: { invoice: Invoice; onClose: () => void; onDone: () => void }) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const cancel = useMutation({
    mutationFn: () => {
      const body = { version: invoice.version, reason: reason.trim() }
      return api<unknown>(`/pharmacy/purchases/${invoice.id}/cancel`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone()
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      if (err.field === 'reason') return setReasonError(err.message)
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    if (!reason.trim()) return setReasonError('Enter the reason')
    setReasonError(undefined)
    cancel.mutate()
  }
  return (
    <Dialog
      title={`Cancel invoice ${invoice.invoice_number}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Keep invoice</Button>
          <Button variant="danger" busy={cancel.isPending} onClick={submit}>
            Cancel this invoice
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
        <Note tone="warn">
          Cancelling takes the stock of this invoice off again and reverses what is owed to the supplier. It is refused once a payment or a return applies, or stock from it
          has been used. Enter the corrected invoice afterwards.
        </Note>
        <TextArea label="Reason" required maxLength={500} value={reason} error={reasonError} onChange={(e) => setReason(e.target.value)} />
      </form>
    </Dialog>
  )
}
