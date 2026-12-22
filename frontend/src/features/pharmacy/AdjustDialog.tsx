import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { formatQuantity, isDecimal, keys, usePharmacyOptions, type Batch } from './pharmacyApi'

type Field = 'quantity' | 'reason' | 'note'

/** Adjust the stock of one batch with a reason (PRD #86 req. 4; REQ-PHA-008, BR-PHA-041). The reasons are the clinic's master
 *  and each allows adds, removals or both. The batch's count and ``version`` the user sees are sent, so a count that changed
 *  since is refused; a removal larger than on hand is refused by the server, never clamped. */
export function AdjustDialog({ itemName, batch, onClose, onDone }: { itemName: string; batch: Batch; onClose: () => void; onDone: (message: string) => void }) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const options = usePharmacyOptions()
  const [direction, setDirection] = useState<'in' | 'out'>('out')
  const [quantity, setQuantity] = useState('')
  const [reasonId, setReasonId] = useState('')
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)

  const reasons = (options.data?.reasons ?? []).filter((r) => r.direction === direction || r.direction === 'both')
  const save = useMutation({
    mutationFn: () => {
      const body = {
        batch_id: batch.id,
        direction,
        quantity: quantity.trim(),
        reason_id: Number(reasonId),
        ...(note.trim() ? { note: note.trim() } : {}),
        version: batch.version,
      }
      return api<{ quantity_after: string }>('/pharmacy/adjustments', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (result) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Stock adjusted: ${formatQuantity(result.quantity_after)} on hand in batch ${batch.batch_number} of ${itemName}.`)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const field = err.field === 'reason_id' ? 'reason' : err.field
      if (field === 'quantity' || field === 'reason' || field === 'note') return setErrors({ [field]: err.message })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    const found: Partial<Record<Field, string>> = {}
    if (!quantity.trim()) found.quantity = 'Enter the quantity'
    else if (!isDecimal(quantity) || /^0+(\.0*)?$/.test(quantity.trim())) found.quantity = 'Enter a quantity above zero'
    if (!reasonId) found.reason = 'Choose the reason'
    setErrors(found)
    if (Object.keys(found).length === 0) save.mutate()
  }
  return (
    <SidePanel
      title={`Adjust stock · ${itemName} · batch ${batch.batch_number}`}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save adjustment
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
        {options.isError ? <Note tone="error">{options.error.message}</Note> : null}
        {batch.expired ? <Note tone="warn">This batch has expired. It is never sold; remove it here, or return it to the supplier, to clear it.</Note> : null}
        <Hint>On hand: {formatQuantity(batch.quantity)}</Hint>
        <Select
          label="Direction"
          required
          value={direction}
          onChange={(e) => {
            const next = e.target.value as 'in' | 'out'
            setDirection(next)
            setReasonId((current) => ((options.data?.reasons ?? []).some((r) => String(r.id) === current && (r.direction === next || r.direction === 'both')) ? current : ''))
            setErrors({})
          }}
          options={[
            { value: 'out', label: 'Remove stock' },
            { value: 'in', label: 'Add stock' },
          ]}
        />
        <TextField
          label="Quantity"
          required
          inputMode="decimal"
          value={quantity}
          error={errors.quantity}
          onChange={(e) => {
            setQuantity(e.target.value)
            setErrors({})
          }}
        />
        <Select
          label="Reason"
          required
          value={reasonId}
          error={errors.reason}
          hint={options.data && reasons.length === 0 ? 'No reason allows this direction. The clinic adds reasons in Masters.' : undefined}
          onChange={(e) => {
            setReasonId(e.target.value)
            setErrors({})
          }}
          options={[{ value: '', label: 'Choose…' }, ...reasons.map((r) => ({ value: r.id, label: r.name }))]}
        />
        <TextField label="Note" maxLength={500} value={note} error={errors.note} onChange={(e) => setNote(e.target.value)} />
      </form>
    </SidePanel>
  )
}
