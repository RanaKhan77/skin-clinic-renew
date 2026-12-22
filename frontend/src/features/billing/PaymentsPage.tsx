import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot, CardHead } from '../../components/ui/Card'
import { DataTable, RowActions, type Column } from '../../components/ui/DataTable'
import { AmountList, AmountRow, SummaryBox } from '../../components/ui/Detail'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { MoneyInput } from '../../components/ui/MoneyInput'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { formatDate, formatTime } from '../../lib/format'
import { ExistingPatient } from '../appointments/PatientPicker'
import { refOf, usePatientDetails } from '../reception/receptionApi'
import { useAuth } from '../../lib/authContext'
import { errorText, keys, useBillingOptions, useAllOutstanding, useDay, useTodayPayments, type BillingOptions, type BillRow, type PaymentReceipt, type PaymentRow } from './billingApi'
import { rupees } from '../../lib/money'
import { addPaise, fromPaise, isMoneyText, minPaise, toPaise } from './money'
import { BillsTable, StatusBadge } from './parts'
import { useWrite } from './useWrite'
import { PrintDocumentActions } from './prints/PrintDocumentActions'

// Reception > Payments (PRD #95 req. 10, 11, 16, 22; prototype ACT.settle): one payment with several modes, allocated
// across the patient's bills (oldest first, editable); what is left stays on account. The receipt prints from the server.
// The only sums here are exact paise for the allocation shown while typing; the server checks every rule again.

type ModeLine = { key: number; mode: string; amount: string; reference: string }

export function PaymentsPage() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const patientId = Number(params.get('patient') ?? 0)
  return (
    <>
      <PageHeader title="Payments" description="Take a payment, settle the outstanding bills, and keep the rest on account" />
      <Card>
        <CardHead title="Patient" />
        <CardBody>
          {patientId > 0 ? (
            <ChosenPatient id={patientId} onChange={() => setParams({})} />
          ) : (
            <ExistingPatient chosen={null} onChoose={(p) => p && setParams({ patient: String(p.id) })} />
          )}
        </CardBody>
      </Card>
      {patientId > 0 ? can('billing.collect') ? <TakePayment patientId={patientId} /> : <OutstandingOnly patientId={patientId} /> : null}
      <TodayLists />
    </>
  )
}

/** What a user who may view but not take payments sees: the patient's outstanding bills and a hint. */
function OutstandingOnly({ patientId }: { patientId: number }) {
  const outstanding = useAllOutstanding(patientId)
  return (
    <Card>
      <CardHead title="Outstanding bills" />
      {outstanding.isPending ? (
        <LoadingState label="Loading the bills…" />
      ) : outstanding.isError ? (
        <ErrorState message={outstanding.error.message} onRetry={() => void outstanding.refetch()} />
      ) : (
        <>
          {outstanding.data.items.length === 0 ? (
            <EmptyState title="Nothing is outstanding for this patient" icon="bill" />
          ) : (
            <BillsTable label="Outstanding bills" rows={outstanding.data.items} showReceived />
          )}
          <CardBody>
            <Note tone="info">Taking a payment needs the right to take payments. Ask a user who holds it.</Note>
          </CardBody>
        </>
      )}
    </Card>
  )
}

function ChosenPatient({ id, onChange }: { id: number; onChange: () => void }) {
  const details = usePatientDetails(id)
  if (details.isPending) return <LoadingState label="Loading the patient…" />
  if (details.isError) return <ErrorState message={details.error.message} onRetry={() => void details.refetch()} />
  return <ExistingPatient chosen={refOf(details.data)} onChoose={onChange} />
}

/** Oldest first: each bill takes what it is owed from what is left of the payment. */
function autoAllocation(bills: BillRow[], total: bigint): Record<number, string> {
  let left = total
  const out: Record<number, string> = {}
  for (const b of bills) {
    const give = minPaise(toPaise(b.balance), left)
    out[b.id] = fromPaise(give)
    left -= give
  }
  return out
}

function TakePayment({ patientId }: { patientId: number }) {
  const client = useQueryClient()
  const write = useWrite()
  const options = useBillingOptions()
  const outstanding = useAllOutstanding(patientId)
  const [modes, setModes] = useState<ModeLine[]>([{ key: 0, mode: '', amount: '', reference: '' }])
  const [counter, setCounter] = useState(1)
  const [manual, setManual] = useState<Record<number, string> | null>(null)
  const [errors, setErrors] = useState<Record<number, { reference?: string; amount?: string }>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [receipt, setReceipt] = useState<PaymentReceipt | null>(null)
  if (options.isPending || outstanding.isPending) return <LoadingState label="Loading the bills…" />
  if (options.isError) return <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
  if (outstanding.isError) return <ErrorState message={outstanding.error.message} onRetry={() => void outstanding.refetch()} />
  const opts: BillingOptions = options.data
  const bills = outstanding.data.items
  const onAccount = outstanding.data.on_account.find((m) => m.patient_id === patientId)?.amount ?? null
  const modeOf = (l: ModeLine) => opts.payment_modes.find((m) => String(m.id) === (l.mode || String(opts.payment_modes[0]?.id ?? ''))) ?? null
  const total = modes.reduce((sum, l) => addPaise(sum, isMoneyText(l.amount) ? toPaise(l.amount) : 0n), 0n)
  const auto = autoAllocation(bills, total)
  const shown = (b: BillRow) => (manual ? (manual[b.id] ?? '') : (auto[b.id] ?? '0.00'))
  const applied = bills.reduce((sum, b) => addPaise(sum, isMoneyText(shown(b)) ? toPaise(shown(b)) : 0n), 0n)
  const left = total - applied
  const patch = (key: number, p: Partial<ModeLine>) => {
    setFormError(null)
    setErrors({})
    setModes((all) => all.map((l) => (l.key === key ? { ...l, ...p } : l)))
  }

  async function save() {
    const problems: Record<number, { reference?: string; amount?: string }> = {}
    for (const l of modes) {
      const mode = modeOf(l)
      if (l.amount !== '' && !isMoneyText(l.amount)) problems[l.key] = { amount: 'Enter the amount with at most two decimal places.' }
      else if (mode?.needs_reference && toPaise(l.amount) > 0n && !l.reference.trim()) problems[l.key] = { reference: `Enter the reference for ${mode.name}.` }
    }
    setErrors(problems)
    if (Object.keys(problems).length > 0) return
    if (total <= 0n) return setFormError('Enter the amount received.')
    if (left < 0n) return setFormError('The bills are given more than was received. Lower an amount.')
    setBusy(true)
    setFormError(null)
    try {
      const out = await write.send<PaymentReceipt>('POST', '/billing/payments', {
        patient_id: patientId,
        modes: modes
          .filter((l) => toPaise(l.amount) > 0n)
          .map((l) => ({ payment_mode_id: modeOf(l)!.id, amount: l.amount, ...(l.reference.trim() ? { reference: l.reference.trim() } : {}) })),
        allocations: bills.filter((b) => isMoneyText(shown(b)) && toPaise(shown(b)) > 0n).map((b) => ({ bill_id: b.id, amount: shown(b) })),
      })
      void client.invalidateQueries({ queryKey: keys.all })
      setReceipt(out)
    } catch (err) {
      setFormError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  if (receipt)
    return (
      <Card aria-label="Receipt">
        <CardHead title="Receipt" />
        <CardBody>
          <div className="flex flex-col gap-3">
            <Note tone="ok">{`Payment saved. Receipt ${receipt.receipt_number}.`}</Note>
            <AmountList>
              <AmountRow label="Received">{rupees(receipt.amount)}</AmountRow>
              <AmountRow label="Applied to bills">{rupees(receipt.allocated)}</AmountRow>
              <AmountRow label="On account">{rupees(receipt.on_account)}</AmountRow>
            </AmountList>
            <PrintDocumentActions kind="receipt" id={receipt.id} label="receipt" />
          </div>
        </CardBody>
        <CardFoot>
          <Button
            onClick={() => {
              write.forget()
              setReceipt(null)
              setModes([{ key: counter, mode: '', amount: '', reference: '' }])
              setCounter(counter + 1)
              setManual(null)
            }}
          >
            Take another payment
          </Button>
        </CardFoot>
      </Card>
    )

  return (
    <Card>
      <CardHead title="Take a payment" />
      <CardBody>
        <div className="flex flex-col gap-4">
          {onAccount ? <Note tone="info">{`On account (paid in advance): ${rupees(onAccount)}`}</Note> : null}
          {modes.map((l, i) => {
            const mode = modeOf(l)
            return (
              <SummaryBox key={l.key} label={`Payment mode ${i + 1}`}>
                <div className="grid gap-3 md:grid-cols-3">
                  <Select label="Mode" value={mode ? String(mode.id) : ''} onChange={(e) => patch(l.key, { mode: e.target.value })} options={opts.payment_modes.map((m) => ({ value: m.id, label: m.name }))} />
                  <MoneyInput label="Amount" value={l.amount} error={errors[l.key]?.amount} onChange={(v) => patch(l.key, { amount: v })} />
                  {mode?.needs_reference ? (
                    <TextField
                      label={`Reference for ${mode.name}`}
                      value={l.reference}
                      maxLength={60}
                      hint="A card's last four digits only, or the UPI reference"
                      error={errors[l.key]?.reference}
                      onChange={(e) => patch(l.key, { reference: e.target.value })}
                    />
                  ) : null}
                </div>
                {modes.length > 1 ? (
                  <div className="mt-2">
                    <Button size="sm" variant="danger" aria-label={`Remove payment mode ${i + 1}`} onClick={() => setModes((all) => all.filter((x) => x.key !== l.key))}>
                      Remove mode
                    </Button>
                  </div>
                ) : null}
              </SummaryBox>
            )
          })}
          {modes.length < 6 ? (
            <div>
              <Button
                icon="plus"
                onClick={() => {
                  setModes((all) => [...all, { key: counter, mode: '', amount: '', reference: '' }])
                  setCounter(counter + 1)
                }}
              >
                Add mode
              </Button>
            </div>
          ) : null}
          {bills.length === 0 ? (
            <EmptyState title="Nothing is outstanding for this patient" icon="bill">
              Money received now stays on account for later bills.
            </EmptyState>
          ) : (
            <DataTable
              label="Bills to settle"
              rows={bills}
              rowKey={(b) => b.id}
              columns={
                [
                  { key: 'bill', header: 'Bill', cell: (b) => <div>{b.bill_number}<Hint>{formatDate(b.bill_date)}</Hint></div> },
                  { key: 'status', header: 'Status', cell: (b) => <StatusBadge status={b.status} /> },
                  { key: 'balance', header: 'Balance', align: 'right', cell: (b) => rupees(b.balance) },
                  {
                    key: 'apply',
                    header: 'Apply',
                    cell: (b) => (
                      <MoneyInput
                        label={`Apply to ${b.bill_number}`}
                        hideLabel
                        value={shown(b)}
                        onChange={(v) => setManual({ ...Object.fromEntries(bills.map((x) => [x.id, shown(x)])), [b.id]: v })}
                      />
                    ),
                  },
                ] satisfies Column<BillRow>[]
              }
            />
          )}
          <AmountList>
            <AmountRow label="Received now">{rupees(fromPaise(total))}</AmountRow>
            <AmountRow label="Applied to bills">{rupees(fromPaise(applied))}</AmountRow>
          </AmountList>
          <Hint>{`Left on account: ${rupees(fromPaise(left))}`}</Hint>
          {formError ? <Note tone="error">{formError}</Note> : null}
        </div>
      </CardBody>
      <CardFoot>
        <Button variant="primary" busy={busy} onClick={() => void save()}>
          Save payment
        </Button>
      </CardFoot>
    </Card>
  )
}

function TodayLists() {
  const { can } = useAuth()
  const options = useBillingOptions()
  const payments = useTodayPayments(options.data?.today ?? null)
  const day = useDay(null)
  const [applying, setApplying] = useState<PaymentRow | null>(null)
  const refunds = day.data?.transactions.filter((t) => t.kind === 'refund') ?? []
  const columns: Column<PaymentRow>[] = [
    { key: 'receipt', header: 'Receipt', cell: (p) => <div>{p.receipt_number}<Hint>{formatTime(p.paid_at)}</Hint></div> },
    { key: 'patient', header: 'Patient', cell: (p) => p.patient?.full_name ?? '' },
    { key: 'modes', header: 'Modes', cell: (p) => p.modes.join(', ') },
    { key: 'amount', header: 'Amount', align: 'right', cell: (p) => rupees(p.amount) },
    { key: 'left', header: 'Unapplied', align: 'right', cell: (p) => rupees(p.on_account) },
    {
      key: 'actions',
      header: 'Actions',
      hideHeader: true,
      cell: (p) => (
        <RowActions>
          {can('billing.print') ? <PrintDocumentActions kind="receipt" id={p.id} label={`receipt ${p.receipt_number}`} /> : null}
          {can('billing.collect') && /[1-9]/.test(p.on_account) ? (
            <Button size="sm" aria-label={`Apply on account ${p.receipt_number}`} onClick={() => setApplying(p)}>
              Apply on account
            </Button>
          ) : null}
        </RowActions>
      ),
    },
  ]
  return (
    <>
      <Card>
        <CardHead title="Today's payments" />
        {payments.isPending ? (
          <LoadingState label="Loading payments…" />
        ) : payments.isError ? (
          <ErrorState message={payments.error.message} onRetry={() => void payments.refetch()} />
        ) : payments.data.items.length === 0 ? (
          <EmptyState title="No payments today" icon="card">
            Payments taken today appear here.
          </EmptyState>
        ) : (
          <DataTable label="Payments of the day" rows={payments.data.items} rowKey={(p) => p.id} columns={columns} />
        )}
      </Card>
      {refunds.length > 0 ? (
        <Card>
          <CardHead title="Today's refunds" />
          <DataTable
            label="Refunds of the day"
            rows={refunds}
            rowKey={(t) => t.id}
            columns={[
              { key: 'no', header: 'Refund', cell: (t) => t.number },
              { key: 'bill', header: 'Bill', cell: (t) => t.bill_number },
              { key: 'patient', header: 'Patient', cell: (t) => t.patient?.full_name ?? '' },
              { key: 'mode', header: 'Mode', cell: (t) => t.modes.join(', ') },
              { key: 'amount', header: 'Amount', align: 'right', cell: (t) => rupees(t.amount) },
            ]}
          />
        </Card>
      ) : null}
      {applying ? <ApplyDialog payment={applying} onClose={() => setApplying(null)} /> : null}
    </>
  )
}

/** Applies the on-account money of a payment to the patient's outstanding bills (a later allocation). */
function ApplyDialog({ payment, onClose }: { payment: PaymentRow; onClose: () => void }) {
  const client = useQueryClient()
  const write = useWrite()
  const outstanding = useAllOutstanding(payment.patient?.id ?? null, payment.patient !== null)
  const [values, setValues] = useState<Record<number, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function apply() {
    const allocations = Object.entries(values)
      .filter(([, v]) => isMoneyText(v) && toPaise(v) > 0n)
      .map(([id, amount]) => ({ bill_id: Number(id), amount }))
    if (allocations.length === 0) return setError('Enter the amount to apply to a bill.')
    setBusy(true)
    setError(null)
    try {
      await write.send('POST', `/billing/payments/${payment.id}/allocations`, { version: payment.version, allocations })
      await client.invalidateQueries({ queryKey: keys.all })
      onClose()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <SidePanel
      title={`Apply on-account money · ${payment.receipt_number}`}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Close</PanelCancel>
          <Button variant="primary" busy={busy} onClick={() => void apply()}>
            Apply
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Hint>{`Not yet applied: ${rupees(payment.on_account)}`}</Hint>
        {outstanding.isPending ? (
          <LoadingState label="Loading the bills…" />
        ) : outstanding.isError ? (
          <ErrorState message={outstanding.error.message} />
        ) : outstanding.data.items.length === 0 ? (
          <Hint>Nothing is outstanding for this patient.</Hint>
        ) : (
          outstanding.data.items.map((b) => (
            <MoneyInput key={b.id} label={`Apply to ${b.bill_number}`} hint={`Balance ${rupees(b.balance)}`} value={values[b.id] ?? ''} onChange={(v) => setValues((all) => ({ ...all, [b.id]: v }))} />
          ))
        )}
        {error ? <Note tone="error">{error}</Note> : null}
      </div>
    </SidePanel>
  )
}
