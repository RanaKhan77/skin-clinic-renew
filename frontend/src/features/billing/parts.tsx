import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Badge, Hint } from '../../components/ui/Misc'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { DataTable, type Column } from '../../components/ui/DataTable'
import { Note } from '../../components/ui/Misc'
import { TextArea } from '../../components/ui/TextField'
import { formatDate } from '../../lib/format'
import { errorText, STATUS_TEXT, STATUS_TONE, type BillRow } from './billingApi'
import { rupees } from '../../lib/money'

/** The status of a bill in the colour every screen gives it. */
export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? 'grey'}>{STATUS_TEXT[status] ?? status}</Badge>
}

/** A dialog that asks for a reason (and, through ``children``, more) before one action. The reason is required here as
 *  the server requires it; the server's refusal is shown in the dialog. */
export function ReasonDialog({
  title,
  submitLabel,
  emptyMessage,
  danger = false,
  onSubmit,
  onClose,
  validate,
  children,
}: {
  title: string
  submitLabel: string
  /** Shown when the reason is empty. */
  emptyMessage: string
  danger?: boolean
  onSubmit: (reason: string) => Promise<void>
  onClose: () => void
  /** Another check before the request; a message stops it. */
  validate?: () => string | null
  children?: ReactNode
}) {
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setError(null)
    const text = reason.trim()
    if (!text) {
      setReasonError(emptyMessage)
      return
    }
    setReasonError(undefined)
    const refused = validate?.() ?? null
    if (refused) {
      setError(refused)
      return
    }
    setBusy(true)
    try {
      await onSubmit(text)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Close</Button>
          <Button variant={danger ? 'danger' : 'primary'} busy={busy} onClick={() => void submit()}>
            {submitLabel}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {children}
        <TextArea label="Reason" required value={reason} maxLength={500} error={reasonError} onChange={(e) => setReason(e.target.value)} />
        {error ? <Note tone="error">{error}</Note> : null}
      </div>
    </Dialog>
  )
}

/** The list of bills of the Billing and Outstanding tabs. */
export function BillsTable({ label, rows, showReceived = false }: { label: string; rows: BillRow[]; showReceived?: boolean }) {
  const columns: Column<BillRow>[] = [
    {
      key: 'bill',
      header: 'Bill',
      cell: (b) => (
        <div>
          <Link to={`/reception/billing/bills/${b.id}`}>{b.bill_number}</Link>
          <Hint>{formatDate(b.bill_date)}</Hint>
        </div>
      ),
    },
    {
      key: 'patient',
      header: 'Patient',
      cell: (b) => (
        <div>
          {b.patient.full_name}
          <Hint>{b.patient.patient_number}</Hint>
        </div>
      ),
    },
    { key: 'type', header: 'Type', cell: (b) => b.category ?? (b.kind === 'consultation' ? 'Consultation' : 'Procedure') },
    { key: 'total', header: 'Total', align: 'right', cell: (b) => rupees(b.total) },
    ...(showReceived ? [{ key: 'received', header: 'Received', align: 'right' as const, cell: (b: BillRow) => rupees(b.received) }] : []),
    { key: 'balance', header: 'Balance', align: 'right', cell: (b) => rupees(b.balance) },
    { key: 'status', header: 'Status', cell: (b) => <StatusBadge status={b.status} /> },
  ]
  return <DataTable label={label} rows={rows} rowKey={(b) => b.id} columns={columns} muted={(b) => b.status === 'cancelled'} />
}
