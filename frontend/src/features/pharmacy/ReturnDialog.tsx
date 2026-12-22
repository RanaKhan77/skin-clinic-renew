import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { addQuantities, formatQuantity, isDecimal, isZero, keys, query, useBatchDetail, useInvoice, useList, type InvoiceList, type ReturnRow } from './pharmacyApi'

type Field = 'invoice' | 'line' | 'quantity' | 'reason'

/** Return stock to the supplier it was bought from (PRD #86 req. 5; REQ-PHA-008): an invoice line, a quantity and a reason.
 *  The batch count the user sees on screen is sent, so a count that changed since is refused. */
export function ReturnDialog({
  supplierId,
  supplierName,
  initial,
  onClose,
  onDone,
}: {
  supplierId: number
  supplierName: string
  /** An invoice and line chosen on the invoice page. */
  initial?: { invoiceId: number; lineId: number }
  onClose: () => void
  onDone: (message: string) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [invoiceId, setInvoiceId] = useState(initial ? String(initial.invoiceId) : '')
  const [lineId, setLineId] = useState(initial ? String(initial.lineId) : '')
  const [quantity, setQuantity] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)

  const invoices = useList<InvoiceList>('return-invoices', `/pharmacy/purchases${query({ supplier_id: supplierId, status: 'saved' })}`)
  const detail = useInvoice(invoiceId ? Number(invoiceId) : null)
  const invoice = detail.data?.invoice
  const line = invoice?.lines.find((l) => String(l.id) === lineId)
  const batch = useBatchDetail(line?.medicine_batch_id ?? null)

  const listed = invoices.data?.items ?? []
  const invoiceOptions = [
    ...listed.map((i) => ({ value: i.id, label: `${i.invoice_number} · ${i.entry_number}` })),
    ...(invoice && !listed.some((i) => i.id === invoice.id) ? [{ value: invoice.id, label: `${invoice.invoice_number} · ${invoice.entry_number}` }] : []),
  ]
  const returned = addQuantities((detail.data?.returns ?? []).filter((r) => String(r.supplier_invoice_line_id) === lineId).map((r) => r.quantity))

  const record = useMutation({
    mutationFn: () => {
      const body = { invoice_line_id: Number(lineId), quantity: quantity.trim(), reason: reason.trim(), batch_version: batch.data?.batch.version }
      return api<{ return: ReturnRow }>('/pharmacy/returns', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: ({ return: row }) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Return ${row.return_number} recorded: ${formatQuantity(row.quantity)} × ${row.item_name}, batch ${row.batch_number}. The supplier is credited.`)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const field = err.field === 'invoice_line_id' ? 'line' : err.field
      if (field === 'line' || field === 'quantity' || field === 'reason') return setErrors({ [field]: err.message })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    const found: Partial<Record<Field, string>> = {}
    if (!invoiceId) found.invoice = 'Choose the invoice'
    else if (!lineId) found.line = 'Choose the line'
    if (!quantity.trim()) found.quantity = 'Enter the quantity'
    else if (!isDecimal(quantity)) found.quantity = 'Enter a number'
    if (!reason.trim()) found.reason = 'Enter the reason'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    if (!batch.data) return setError('The batch count is still loading. Try again in a moment.')
    record.mutate()
  }
  return (
    <SidePanel
      title={`Return to ${supplierName}`}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={record.isPending} onClick={submit}>
            Return stock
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
        {invoices.isError ? <Note tone="error">{invoices.error.message}</Note> : null}
        <Select
          label="Invoice"
          required
          value={invoiceId}
          error={errors.invoice}
          hint={invoices.isPending ? 'Loading the invoices…' : listed.length === 0 ? 'No saved invoices of this supplier.' : undefined}
          onChange={(e) => {
            setInvoiceId(e.target.value)
            setLineId('')
            setErrors({})
          }}
          options={[{ value: '', label: 'Choose…' }, ...invoiceOptions]}
        />
        <Select
          label="Line"
          required
          value={lineId}
          disabled={!invoice}
          error={errors.line}
          onChange={(e) => {
            setLineId(e.target.value)
            setErrors({})
          }}
          options={[
            { value: '', label: invoice ? 'Choose…' : 'Choose the invoice first' },
            ...(invoice?.lines ?? []).map((l) => ({ value: l.id, label: `${l.item_name} · batch ${l.batch_number}` })),
          ]}
        />
        {line ? (
          <Hint>
            {batch.data ? `On hand: ${formatQuantity(batch.data.batch.quantity)}. ` : 'Reading the batch count… '}
            Bought {formatQuantity(line.quantity)}
            {!isZero(line.free_quantity) ? ` plus ${formatQuantity(line.free_quantity)} free` : ''}
            {!isZero(returned) ? `; already returned ${returned}` : ''}.
          </Hint>
        ) : null}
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
        <TextField
          label="Reason"
          required
          maxLength={200}
          value={reason}
          error={errors.reason}
          onChange={(e) => {
            setReason(e.target.value)
            setErrors({})
          }}
        />
      </form>
    </SidePanel>
  )
}
