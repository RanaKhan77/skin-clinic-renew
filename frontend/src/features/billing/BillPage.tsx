import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { DataTable, type Column } from '../../components/ui/DataTable'
import { AmountList, AmountRow, Detail, DetailList } from '../../components/ui/Detail'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { MoneyInput } from '../../components/ui/MoneyInput'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { TotalsBox } from '../../components/ui/TotalsBox'
import { formatDate, formatDateTime } from '../../lib/format'
import { keys, printKindOf, useBill, useBillingOptions, type BillDetail, type BillLine } from './billingApi'
import { rupees } from '../../lib/money'
import { isMoneyText } from './money'
import { ReasonDialog, StatusBadge } from './parts'
import { useWrite } from './useWrite'
import { PrintDocumentActions } from './prints/PrintDocumentActions'

// The Bill page (PRD #95 req. 11 to 15, 22; prototype billHTML and ACT.editBill / ACT.cancelBill): the stored bill with its
// lines, totals, payments, refunds and versions, and the actions the server allows (its ``can`` flags).

type Dialog = 'cancel' | 'refund' | 'edit' | null

export function BillPage() {
  const id = Number(useParams().billId)
  const bill = useBill(id)
  if (bill.isPending) return <LoadingState label="Loading the bill…" />
  if (bill.isError) return <ErrorState message={bill.error.message} onRetry={() => void bill.refetch()} />
  return <BillView bill={bill.data} />
}

const lineColumns: Column<BillLine>[] = [
  { key: 'no', header: '#', cell: (l) => l.line_no },
  {
    key: 'item',
    header: 'Item',
    cell: (l) => (
      <div>
        {l.item_name}
        <Hint>{[l.hsn_sac ? `HSN/SAC ${l.hsn_sac}` : null, l.corporate_discount_name, l.comment].filter(Boolean).join(' · ')}</Hint>
      </div>
    ),
  },
  { key: 'qty', header: 'Qty', align: 'right', cell: (l) => l.quantity },
  { key: 'rate', header: 'Rate', align: 'right', cell: (l) => rupees(l.rate) },
  { key: 'discount', header: 'Discount', align: 'right', cell: (l) => rupees(l.discount) },
  { key: 'taxable', header: 'Taxable', align: 'right', cell: (l) => rupees(l.taxable) },
  { key: 'gst', header: 'GST', align: 'right', cell: (l) => `CGST ${l.cgst_pct}% · SGST ${l.sgst_pct}%` },
  { key: 'amount', header: 'Amount', align: 'right', cell: (l) => rupees(l.amount) },
]

function BillView({ bill }: { bill: BillDetail }) {
  const navigate = useNavigate()
  const [dialog, setDialog] = useState<Dialog>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const can = bill.can
  const cancelled = bill.status === 'cancelled'
  return (
    <>
      <PageHeader
        title={`Bill ${bill.bill_number}`}
        description={`${bill.patient?.full_name ?? ''} · ${bill.category?.name ?? bill.kind} · ${formatDate(bill.bill_date)}`}
        actions={
          <>
            {can.collect && bill.patient ? <Link to={`/reception/payments?patient=${bill.patient.id}`}>Take payment</Link> : null}
            {can.edit ? (
              <Button
                onClick={() => (bill.kind === 'procedure' ? void navigate(`/reception/billing/new?bill=${bill.id}`) : setDialog('edit'))}
              >
                Edit
              </Button>
            ) : null}
            {can.refund ? <Button onClick={() => setDialog('refund')}>Refund</Button> : null}
            {can.cancel ? (
              <Button variant="danger" onClick={() => setDialog('cancel')}>
                Cancel bill
              </Button>
            ) : null}
          </>
        }
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      {cancelled ? (
        <Note tone="error">{`Cancelled${bill.cancelled_by ? ` by ${bill.cancelled_by}` : ''}${bill.cancelled_at ? ` on ${formatDate(bill.cancelled_at)}` : ''}: ${bill.cancel_reason ?? ''}`}</Note>
      ) : null}
      <Card>
        <CardHead title="Bill" actions={<StatusBadge status={bill.status} />} />
        <CardBody>
          <div className="flex flex-col gap-4">
            <DetailList>
              <Detail label="Patient">{bill.patient ? `${bill.patient.full_name} · ${bill.patient.patient_number}` : null}</Detail>
              <Detail label="Visit">{bill.visit?.visit_number}</Detail>
              <Detail label="Doctor">{bill.doctor?.name}</Detail>
              <Detail label="Payment head">{bill.payment_head?.name}</Detail>
              <Detail label="Billed by">{bill.billed_by ? `${bill.billed_by} · ${formatDateTime(bill.billed_at)}` : null}</Detail>
              <Detail label="Settled">{bill.settled_by && bill.settled_at ? `${bill.settled_by} · ${formatDateTime(bill.settled_at)}` : null}</Detail>
              {bill.edit_count > 0 ? <Detail label="Edited">{`${bill.edited_by ?? ''} · ${bill.edited_at ? formatDateTime(bill.edited_at) : ''} · ${bill.edit_count} ${bill.edit_count === 1 ? 'time' : 'times'}`}</Detail> : null}
            </DetailList>
            <DataTable label="Bill lines" rows={bill.lines} rowKey={(l) => l.line_no} columns={lineColumns} />
            <TotalsBox
              label="Bill totals"
              rows={[
                { label: 'Gross', amount: bill.gross },
                { label: 'Discount', amount: bill.discount },
                { label: 'Taxable', amount: bill.taxable },
                { label: 'CGST', amount: bill.cgst },
                { label: 'SGST', amount: bill.sgst },
                ...(/[1-9]/.test(bill.igst) ? [{ label: 'IGST', amount: bill.igst }] : []),
                ...(/[1-9]/.test(bill.cess) ? [{ label: 'Cess', amount: bill.cess }] : []),
              ]}
              roundOff={bill.round_off}
              total={bill.total}
              words={bill.total_in_words}
            >
              <AmountList>
                <AmountRow label="Received">{rupees(bill.received)}</AmountRow>
                <AmountRow label="Balance">{rupees(bill.balance)}</AmountRow>
              </AmountList>
            </TotalsBox>
            {can.print ? (
              <div className="flex flex-wrap gap-4">
                <PrintDocumentActions kind={printKindOf(bill.kind)} id={bill.id} label="bill" />
                {bill.visit ? <PrintDocumentActions kind="consolidated_bill" id={bill.visit.id} label="consolidated bill of the visit" /> : null}
              </div>
            ) : null}
          </div>
        </CardBody>
      </Card>
      {bill.allocations.length > 0 ? (
        <Card aria-label="Payments applied">
          <CardHead title="Payments applied" />
          <DataTable
            label="Payments applied to the bill"
            rows={bill.allocations}
            rowKey={(a) => a.id}
            columns={[
              { key: 'receipt', header: 'Receipt', cell: (a) => a.receipt_number },
              { key: 'on', header: 'Date', cell: (a) => formatDate(a.allocated_on) },
              { key: 'modes', header: 'Modes', cell: (a) => a.modes.map((m) => `${m.name} ${rupees(m.amount)}`).join(', ') },
              { key: 'amount', header: 'Applied', align: 'right', cell: (a) => rupees(a.amount) },
              { key: 'print', header: 'Receipt print', hideHeader: true, cell: (a) => (can.print ? <PrintDocumentActions kind="receipt" id={a.payment_id} label={`receipt ${a.receipt_number}`} /> : null) },
            ]}
          />
        </Card>
      ) : null}
      {bill.refunds.length > 0 ? (
        <Card aria-label="Refunds">
          <CardHead title="Refunds" />
          <DataTable
            label="Refunds of the bill"
            rows={bill.refunds}
            rowKey={(r) => r.id}
            columns={[
              { key: 'no', header: 'Refund', cell: (r) => r.refund_number },
              { key: 'on', header: 'Date', cell: (r) => formatDate(r.refunded_at) },
              { key: 'mode', header: 'Mode', cell: (r) => r.mode },
              { key: 'reason', header: 'Reason', cell: (r) => `${r.reason}${r.approved_by ? ` · approved by ${r.approved_by}` : ''}` },
              { key: 'amount', header: 'Amount', align: 'right', cell: (r) => rupees(r.amount) },
              { key: 'print', header: 'Refund note print', hideHeader: true, cell: (r) => (can.print ? <PrintDocumentActions kind="refund_note" id={r.id} label={`refund note ${r.refund_number}`} /> : null) },
            ]}
          />
        </Card>
      ) : null}
      {bill.versions.length > 0 ? (
        <Card aria-label="Earlier versions">
          <CardHead title="Earlier versions" />
          <CardBody>
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              {bill.versions.map((v) => (
                <li key={v.number}>
                  <b>{`Version ${v.number}`}</b> · {v.edited_by ?? ''} · {formatDateTime(v.edited_at)}
                  <Hint>{v.reason}</Hint>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
      {dialog === 'cancel' ? <CancelDialog bill={bill} onClose={() => setDialog(null)} onDone={(t) => { setDialog(null); setFlash(t) }} /> : null}
      {dialog === 'refund' ? <RefundDialog bill={bill} onClose={() => setDialog(null)} onDone={(t) => { setDialog(null); setFlash(t) }} /> : null}
      {dialog === 'edit' ? <EditDialog bill={bill} onClose={() => setDialog(null)} onDone={(t) => { setDialog(null); setFlash(t) }} /> : null}
    </>
  )
}

type DialogProps = { bill: BillDetail; onClose: () => void; onDone: (text: string) => void }

function CancelDialog({ bill, onClose, onDone }: DialogProps) {
  const client = useQueryClient()
  const write = useWrite()
  return (
    <ReasonDialog
      title="Cancel bill"
      submitLabel="Cancel this bill"
      danger
      emptyMessage="Enter the reason for the cancel."
      onClose={onClose}
      onSubmit={async (reason) => {
        await write.send('POST', `/billing/bills/${bill.id}/cancel`, { version: bill.version, reason })
        await client.invalidateQueries({ queryKey: keys.all })
        onDone('The bill is cancelled.')
      }}
    >
      <Hint>The bill stays on record, marked Cancelled, with this reason. A bill with money received is refunded first.</Hint>
    </ReasonDialog>
  )
}

function RefundDialog({ bill, onClose, onDone }: DialogProps) {
  const client = useQueryClient()
  const write = useWrite()
  const options = useBillingOptions()
  const modes = options.data?.payment_modes ?? []
  const [amount, setAmount] = useState('')
  const [mode, setMode] = useState('')
  const [reference, setReference] = useState('')
  const chosen = modes.find((m) => String(m.id) === (mode || String(modes[0]?.id ?? ''))) ?? null
  return (
    <ReasonDialog
      title="Refund"
      submitLabel="Record refund"
      emptyMessage="Enter the reason for the refund."
      onClose={onClose}
      validate={() => {
        if (!isMoneyText(amount)) return 'Enter the amount to refund.'
        if (!chosen) return 'Choose the payment mode.'
        if (chosen.needs_reference && !reference.trim()) return `Enter the reference for ${chosen.name}.`
        return null
      }}
      onSubmit={async (reason) => {
        await write.send('POST', `/billing/bills/${bill.id}/refunds`, { amount, payment_mode_id: chosen?.id, ...(reference.trim() ? { reference: reference.trim() } : {}), reason })
        await client.invalidateQueries({ queryKey: keys.all })
        onDone('The refund is recorded.')
      }}
    >
      <Hint>{`Received so far ${rupees(bill.received)}. A refund cannot be more than that.`}</Hint>
      <MoneyInput label="Amount" value={amount} onChange={setAmount} />
      <Select label="Mode" value={chosen ? String(chosen.id) : ''} onChange={(e) => setMode(e.target.value)} options={modes.map((m) => ({ value: m.id, label: m.name }))} />
      <TextField label="Reference" value={reference} maxLength={60} hint="For a card, the last four digits only" onChange={(e) => setReference(e.target.value)} />
    </ReasonDialog>
  )
}

function EditDialog({ bill, onClose, onDone }: DialogProps) {
  const client = useQueryClient()
  const write = useWrite()
  const options = useBillingOptions()
  const [head, setHead] = useState(bill.payment_head ? String(bill.payment_head.id) : '')
  const heads = options.data?.payment_heads ?? []
  return (
    <ReasonDialog
      title="Edit bill"
      submitLabel="Save the edit"
      emptyMessage="Enter the reason for the edit."
      onClose={onClose}
      validate={() => (options.data?.payment_head_required && !head ? 'Choose the payment head.' : null)}
      onSubmit={async (reason) => {
        await write.send('PUT', `/billing/bills/${bill.id}`, {
          version: bill.version,
          reason,
          ...(head ? { payment_head_id: Number(head) } : {}),
          lines: bill.lines.map((l) => ({ item_kind: l.item_kind, journey_id: l.journey_id })),
        })
        await client.invalidateQueries({ queryKey: keys.all })
        onDone('The bill is edited. The earlier version is kept.')
      }}
    >
      <Hint>The fees are worked out again from the visit's charges. The number stays the same and the earlier version is kept.</Hint>
      {heads.length > 0 ? (
        <Select label="Payment head" value={head} onChange={(e) => setHead(e.target.value)} options={[{ value: '', label: 'Choose the payment head' }, ...heads.map((h) => ({ value: h.id, label: h.name }))]} />
      ) : null}
    </ReasonDialog>
  )
}
