import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextArea, TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { toPaise } from '../../lib/money'
import { useRequestId } from '../reception/idempotency'
import { AllocationGrid } from './AllocationGrid'
import { allocatedPaise, isDecimal, keys, leftText, oldestFirst, usePharmacyOptions, type OpenInvoice, type Payment } from './pharmacyApi'

type Allocation = { invoice_id: number; amount: string }
type Field = 'paid_on' | 'payment_mode_id' | 'reference' | 'amount' | 'notes'
const FIELDS: string[] = ['paid_on', 'payment_mode_id', 'reference', 'amount', 'notes']

/** The non-empty allocations in grid order, and a message for each typed value that is not an amount. */
function readAllocations(invoices: OpenInvoice[], values: Record<number, string>): { sent: Allocation[]; bad: Record<number, string> } {
  const sent: Allocation[] = []
  const bad: Record<number, string> = {}
  for (const i of oldestFirst(invoices)) {
    const v = (values[i.id] ?? '').trim()
    if (!v) continue
    if (!isDecimal(v) || (toPaise(v) ?? 0n) === 0n) bad[i.id] = 'Enter an amount'
    else sent.push({ invoice_id: i.id, amount: v })
  }
  return { sent, bad }
}

/** Map the server's ``allocations[k].amount`` back to the invoice the k-th sent allocation was for. */
function allocationField(field: string | null, sent: Allocation[]): number | null {
  const m = field ? /^allocations\[(\d+)\]/.exec(field) : null
  return m ? (sent[Number(m[1])]?.invoice_id ?? null) : null
}

/** Record a supplier payment (PRD #86 req. 6; REQ-PHA-009): date, mode, reference, amount, and the invoices it settles. */
export function PaymentDialog({
  supplier,
  invoices,
  onClose,
  onDone,
}: {
  supplier: { id: number; name: string }
  invoices: OpenInvoice[]
  onClose: () => void
  onDone: (message: string) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const options = usePharmacyOptions()
  const [paidOn, setPaidOn] = useState<string | null>(null)
  const [modeId, setModeId] = useState('')
  const [reference, setReference] = useState('')
  const [amount, setAmount] = useState('')
  const [notes, setNotes] = useState('')
  const [values, setValues] = useState<Record<number, string>>({})
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({})
  const [error, setError] = useState<string | null>(null)
  const date = paidOn ?? options.data?.today ?? ''

  const record = useMutation({
    mutationFn: (sent: Allocation[]) => {
      const body = {
        supplier_id: supplier.id,
        paid_on: date,
        payment_mode_id: Number(modeId),
        ...(reference.trim() ? { reference: reference.trim() } : {}),
        amount: amount.trim(),
        ...(notes.trim() ? { notes: notes.trim() } : {}),
        allocations: sent,
      }
      return api<{ payment: Payment }>('/pharmacy/supplier-payments', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: ({ payment }) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Payment ${payment.payment_number} recorded.`)
    },
    onError: (err, sent) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const invoiceId = allocationField(err.field, sent)
      if (invoiceId !== null) return setRowErrors({ [invoiceId]: err.message })
      if (err.field && FIELDS.includes(err.field)) return setErrors({ [err.field]: err.message })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    const found: Partial<Record<Field, string>> = {}
    const { sent, bad } = readAllocations(invoices, values)
    if (!date) found.paid_on = 'Enter the payment date'
    if (!modeId) found.payment_mode_id = 'Choose the payment mode'
    if (!amount.trim()) found.amount = 'Enter the amount paid'
    else if (!isDecimal(amount) || (toPaise(amount) ?? 0n) === 0n) found.amount = 'Enter an amount above zero'
    else if (allocatedPaise(values) > (toPaise(amount) ?? 0n)) found.amount = 'The amounts applied are more than the payment'
    setErrors(found)
    setRowErrors(bad)
    if (Object.keys(found).length === 0 && Object.keys(bad).length === 0) record.mutate(sent)
  }
  return (
    <SidePanel
      title={`Record payment · ${supplier.name}`}
      wide
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={record.isPending} onClick={submit}>
            Record payment
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        <div className="grid gap-3 md:grid-cols-2">
          <TextField label="Payment date" type="date" required max={options.data?.today} value={date} error={errors.paid_on} onChange={(e) => setPaidOn(e.target.value)} />
          <Select
            label="Payment mode"
            required
            value={modeId}
            error={errors.payment_mode_id}
            onChange={(e) => setModeId(e.target.value)}
            options={[{ value: '', label: 'Choose…' }, ...(options.data?.payment_modes ?? []).map((m) => ({ value: m.id, label: m.name }))]}
          />
          <TextField label="Reference" maxLength={60} value={reference} error={errors.reference} onChange={(e) => setReference(e.target.value)} />
          <TextField label="Amount paid" required inputMode="decimal" value={amount} error={errors.amount} onChange={(e) => setAmount(e.target.value)} />
          <TextField label="Notes" maxLength={500} className="md:col-span-2" value={notes} error={errors.notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        <AllocationGrid
          invoices={invoices}
          amount={amount}
          values={values}
          errors={rowErrors}
          onChange={(v) => {
            setValues(v)
            setRowErrors({})
          }}
        />
        <Hint>{leftText(amount, values)}</Hint>
      </form>
    </SidePanel>
  )
}

/** Apply what is on account of a payment to invoices later (same checks as recording it). */
export function AllocateDialog({
  payment,
  invoices,
  onClose,
  onDone,
}: {
  payment: Payment
  invoices: OpenInvoice[]
  onClose: () => void
  onDone: (message: string) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [values, setValues] = useState<Record<number, string>>({})
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({})
  const [error, setError] = useState<string | null>(null)
  const apply = useMutation({
    mutationFn: (sent: Allocation[]) => {
      const body = { version: payment.version, allocations: sent }
      return api<{ payment: Payment }>(`/pharmacy/supplier-payments/${payment.id}/allocations`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Payment ${payment.payment_number} was applied to the invoices.`)
    },
    onError: (err, sent) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const invoiceId = allocationField(err.field, sent)
      if (invoiceId !== null) return setRowErrors({ [invoiceId]: err.message })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    const { sent, bad } = readAllocations(invoices, values)
    setRowErrors(bad)
    if (Object.keys(bad).length > 0) return
    if (sent.length === 0) return setError('Enter an amount for at least one invoice')
    if (allocatedPaise(values) > (toPaise(payment.unapplied) ?? 0n)) return setError('The amounts applied are more than what is on account')
    apply.mutate(sent)
  }
  return (
    <SidePanel
      title={`Apply payment ${payment.payment_number}`}
      wide
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={apply.isPending} onClick={submit}>
            Apply to invoices
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        <AllocationGrid
          invoices={invoices}
          amount={payment.unapplied}
          values={values}
          errors={rowErrors}
          onChange={(v) => {
            setValues(v)
            setRowErrors({})
          }}
        />
        <Hint>{leftText(payment.unapplied, values)}</Hint>
      </form>
    </SidePanel>
  )
}

/** Cancel a payment with a reason: its allocations are released and the supplier's ledger is reversed. */
export function CancelPaymentDialog({ payment, onClose, onDone }: { payment: Payment; onClose: () => void; onDone: (message: string) => void }) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const cancel = useMutation({
    mutationFn: () => {
      const body = { version: payment.version, reason: reason.trim() }
      return api<unknown>(`/pharmacy/supplier-payments/${payment.id}/cancel`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`Payment ${payment.payment_number} was cancelled.`)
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
      title={`Cancel payment ${payment.payment_number}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Keep payment</Button>
          <Button variant="danger" busy={cancel.isPending} onClick={submit}>
            Cancel this payment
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
        <Note tone="warn">The invoices it settled become outstanding again and the supplier&apos;s ledger is reversed.</Note>
        <TextArea label="Reason" required maxLength={500} value={reason} error={reasonError} onChange={(e) => setReason(e.target.value)} />
      </form>
    </Dialog>
  )
}
