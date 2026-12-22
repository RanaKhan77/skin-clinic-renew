import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot, CardHead } from '../../components/ui/Card'
import { DataTable, RowActions, type Column } from '../../components/ui/DataTable'
import { AmountList, AmountRow, SummaryBox } from '../../components/ui/Detail'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Badge, Hint, Note, PageHeader } from '../../components/ui/Misc'
import { MoneyInput } from '../../components/ui/MoneyInput'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate, formatDateTime, formatTime } from '../../lib/format'
import { errorText, keys, useBillingOptions, useDay, type BillingOptions, type DayTransaction, type DayView, type ExpenseRow } from './billingApi'
import { rupees } from '../../lib/money'
import { isMoneyText } from './money'
import { ReasonDialog } from './parts'
import { useWrite } from './useWrite'
import { PrintDocumentActions } from './prints/PrintDocumentActions'

// Reception > Day close (PRD #95 req. 17; prototype PAGES.dayclose): the day's expenses, collections by mode, expected cash,
// counted cash and the close; a closed day is locked and an administrator reopens it with a reason. Every figure is the
// server's; the screen adds nothing up.

const KIND_TEXT: Record<string, string> = { payment: 'Payment', refund: 'Refund', cancel: 'Cancel', expense: 'Expense' }

export function DayClosePage() {
  const [params, setParams] = useSearchParams()
  const date = params.get('date')
  const day = useDay(date)
  const options = useBillingOptions()
  if (day.isPending || options.isPending) return <LoadingState label="Loading the day…" />
  if (day.isError) return <ErrorState message={day.error.message} onRetry={() => void day.refetch()} />
  if (options.isError) return <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
  return <DayView day={day.data} options={options.data} onDate={(d) => setParams(d ? { date: d } : {})} />
}

function DayView({ day, options, onDate }: { day: DayView; options: BillingOptions; onDate: (date: string) => void }) {
  const { can } = useAuth()
  const closed = day.close
  return (
    <>
      <PageHeader
        title="Day close"
        description={`${formatDate(day.date)} · petty expenses, cash count and closing`}
        actions={
          <>
            <TextField label="Day" type="date" value={day.date} max={day.today} onChange={(e) => e.target.value && onDate(e.target.value)} />
            {closed ? <Badge tone="green">{`Closed by ${closed.closed_by ?? ''} · ${closed.closed_at ? formatDateTime(closed.closed_at) : ''}`}</Badge> : <Badge tone="amber">Open</Badge>}
          </>
        }
      />
      <div className="grid items-start gap-[18px] md:grid-cols-2">
        <Expenses day={day} options={options} />
        <Cash day={day} options={options} canPrint={can('billing.print')} />
      </div>
      {day.history.length > 0 ? (
        <Card aria-label="Earlier closes">
          <CardHead title="Earlier closes of this day" />
          <CardBody>
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              {day.history.map((h) => (
                <li key={h.id}>
                  {`Earlier close by ${h.closed_by ?? ""}, counted ${rupees(h.counted_cash)}, difference ${rupees(h.difference)}`}
                  <Hint>{`Reopened by ${h.reopened_by ?? ''}${h.reopened_at ? ` on ${formatDateTime(h.reopened_at)}` : ''}: ${h.reopen_reason ?? ''}`}</Hint>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
      <Transactions rows={day.transactions} />
    </>
  )
}

function Expenses({ day, options }: { day: DayView; options: BillingOptions }) {
  const client = useQueryClient()
  const write = useWrite()
  const [head, setHead] = useState('')
  const [mode, setMode] = useState('')
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState<ExpenseRow | null>(null)
  const [removing, setRemoving] = useState<ExpenseRow | null>(null)
  const headId = head || String(options.expense_heads[0]?.id ?? '')
  const modeId = mode || String(options.payment_modes[0]?.id ?? '')

  async function add() {
    if (!isMoneyText(amount) || !/[1-9]/.test(amount)) return setError('Enter the amount.')
    if (!headId) return setError('Choose the expense head.')
    setBusy(true)
    setError(null)
    try {
      await write.send('POST', '/billing/expenses', { expense_head_id: Number(headId), amount, payment_mode_id: Number(modeId), ...(note.trim() ? { note: note.trim() } : {}) })
      await client.invalidateQueries({ queryKey: keys.all })
      write.forget()
      setAmount('')
      setNote('')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const columns: Column<ExpenseRow>[] = [
    { key: 'head', header: 'Head', cell: (e) => <div>{e.expense_head}{e.note ? <Hint>{e.note}</Hint> : null}</div> },
    { key: 'mode', header: 'Paid by', cell: (e) => e.mode },
    { key: 'amount', header: 'Amount', align: 'right', cell: (e) => rupees(e.amount) },
    {
      key: 'actions',
      header: 'Actions',
      hideHeader: true,
      cell: (e) =>
        day.can.edit_expenses ? (
          <RowActions>
            <Button size="sm" aria-label={`Edit expense ${e.expense_head}`} onClick={() => setEditing(e)}>
              Edit
            </Button>
            <Button size="sm" variant="danger" aria-label={`Remove expense ${e.expense_head}`} onClick={() => setRemoving(e)}>
              Remove
            </Button>
          </RowActions>
        ) : null,
    },
  ]
  return (
    <Card>
      <CardHead title="Petty expenses" />
      {day.expense_rows.length === 0 ? <EmptyState title="No expenses yet" icon="list" /> : <DataTable label="Petty expenses" rows={day.expense_rows} rowKey={(e) => e.id} columns={columns} />}
      {day.can.add_expense ? (
        <CardBody>
          <div className="grid gap-3 md:grid-cols-2">
            <Select label="Head" value={headId} onChange={(e) => setHead(e.target.value)} options={options.expense_heads.map((h) => ({ value: h.id, label: h.name }))} />
            <MoneyInput label="Expense amount" value={amount} onChange={setAmount} />
            <Select label="Paid by" value={modeId} onChange={(e) => setMode(e.target.value)} options={options.payment_modes.map((m) => ({ value: m.id, label: m.name }))} />
            <TextField label="Note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </div>
          {error ? <Note tone="error">{error}</Note> : null}
        </CardBody>
      ) : (
        <CardFoot>
          <Hint>{day.close ? 'The day is closed. An administrator can reopen it.' : 'Expenses are added on today only.'}</Hint>
        </CardFoot>
      )}
      {day.can.add_expense ? (
        <CardFoot>
          <Button busy={busy} onClick={() => void add()}>
            Add expense
          </Button>
        </CardFoot>
      ) : null}
      {editing ? <EditExpense row={editing} options={options} onClose={() => setEditing(null)} /> : null}
      {removing ? (
        <ReasonDialog
          title="Remove expense"
          submitLabel="Remove"
          danger
          emptyMessage="Enter the reason for removing the expense."
          onClose={() => setRemoving(null)}
          onSubmit={async (reason) => {
            await write.send('POST', `/billing/expenses/${removing.id}/deactivate`, { version: removing.version, reason })
            await client.invalidateQueries({ queryKey: keys.all })
            setRemoving(null)
          }}
        >
          <Hint>{`${removing.expense_head} · ${rupees(removing.amount)}. The expense stays on record, marked removed.`}</Hint>
        </ReasonDialog>
      ) : null}
    </Card>
  )
}

function EditExpense({ row, options, onClose }: { row: ExpenseRow; options: BillingOptions; onClose: () => void }) {
  const client = useQueryClient()
  const write = useWrite()
  const [head, setHead] = useState(String(row.expense_head_id))
  const [mode, setMode] = useState(String(row.payment_mode_id))
  const [amount, setAmount] = useState(row.amount)
  const [note, setNote] = useState(row.note ?? '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function save() {
    if (!isMoneyText(amount) || !/[1-9]/.test(amount)) return setError('Enter the amount.')
    setBusy(true)
    setError(null)
    try {
      await write.send('PUT', `/billing/expenses/${row.id}`, { version: row.version, expense_head_id: Number(head), amount, payment_mode_id: Number(mode), note: note.trim() })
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
      title="Edit expense"
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Close</PanelCancel>
          <Button variant="primary" busy={busy} onClick={() => void save()}>
            Save expense
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Select label="Head" value={head} onChange={(e) => setHead(e.target.value)} options={options.expense_heads.map((h) => ({ value: h.id, label: h.name }))} />
        <MoneyInput label="Expense amount" value={amount} onChange={setAmount} />
        <Select label="Paid by" value={mode} onChange={(e) => setMode(e.target.value)} options={options.payment_modes.map((m) => ({ value: m.id, label: m.name }))} />
        <TextField label="Note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
        {error ? <Note tone="error">{error}</Note> : null}
      </div>
    </SidePanel>
  )
}

function Cash({ day, canPrint }: { day: DayView; options: BillingOptions; canPrint: boolean }) {
  const client = useQueryClient()
  const write = useWrite()
  const [opening, setOpening] = useState('')
  const [counted, setCounted] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<{ opening?: string; counted?: string; reason?: string }>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [figures, setFigures] = useState<{ expected: string; difference: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [reopening, setReopening] = useState(false)
  const closed = day.close
  const entering = day.opening_cash_entry && !closed && day.can.close

  async function close() {
    setGeneral(null)
    setFigures(null)
    const problems: typeof errors = {}
    if (entering && !isMoneyText(opening)) problems.opening = 'Enter the opening cash.'
    if (!isMoneyText(counted)) problems.counted = 'Enter the cash counted.'
    setErrors(problems)
    if (Object.keys(problems).length > 0) return
    setBusy(true)
    try {
      await write.send('POST', '/billing/day-close', {
        date: day.date,
        ...(entering ? { opening_cash: opening } : {}),
        counted_cash: counted,
        ...(reason.trim() ? { difference_reason: reason.trim() } : {}),
      })
      await client.invalidateQueries({ queryKey: keys.all })
    } catch (err) {
      if (err instanceof ApiError && err.field === 'difference_reason') {
        setErrors({ reason: err.message })
        const d = err.details as { expected_cash?: string; difference?: string } | null
        if (d?.expected_cash && d.difference) setFigures({ expected: d.expected_cash, difference: d.difference })
      } else if (err instanceof ApiError && err.field && ['opening_cash', 'counted_cash'].includes(err.field)) {
        setErrors(err.field === 'opening_cash' ? { opening: err.message } : { counted: err.message })
      } else setGeneral(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card aria-label="Collections and cash">
      <CardHead title="Collections and cash" actions={closed && canPrint ? <PrintDocumentActions kind="day_close" id={closed.id} label="day close" /> : undefined} />
      <CardBody>
        <div className="flex flex-col gap-3">
          {day.by_mode.collections.length === 0 ? (
            <Hint>No payments on this day.</Hint>
          ) : (
            <AmountList>
              {day.by_mode.collections.map((m) => (
                <AmountRow key={m.payment_mode_id} label={m.mode}>
                  {rupees(m.amount)}
                </AmountRow>
              ))}
            </AmountList>
          )}
          <AmountList>
            <AmountRow label="Collected">{rupees(day.collected)}</AmountRow>
            <AmountRow label="Refunded">{rupees(day.refunded)}</AmountRow>
            <AmountRow label="Expenses">{rupees(day.expenses)}</AmountRow>
            {entering ? null : <AmountRow label="Opening cash">{rupees(day.opening_cash)}</AmountRow>}
            {entering ? null : (
              <AmountRow label="Expected cash">
                <b>{rupees(day.expected_cash)}</b>
              </AmountRow>
            )}
          </AmountList>
          {entering ? <Hint>Expected cash is worked out from the opening cash you enter; the close shows it if the count differs.</Hint> : null}
          {entering ? <MoneyInput label="Opening cash" value={opening} error={errors.opening} onChange={setOpening} /> : null}
          {day.opening_source === 'carried' && day.carried_from ? (
            <Hint>{`Opening cash carried from the close of ${formatDate(day.carried_from)}. If that day is closed again with a different count, this day keeps the opening cash stored.`}</Hint>
          ) : null}
          {closed ? (
            <AmountList>
              <AmountRow label="Cash counted">{rupees(closed.counted_cash)}</AmountRow>
              <AmountRow label="Difference">{rupees(closed.difference)}</AmountRow>
            </AmountList>
          ) : null}
          {closed?.difference_reason ? <Hint>{closed.difference_reason}</Hint> : null}
          {!closed && day.can.close ? (
            <>
              <MoneyInput label="Cash counted" value={counted} error={errors.counted} onChange={setCounted} />
              <TextField label="Reason for a difference" value={reason} maxLength={500} error={errors.reason} hint="Needed when the count differs from the expected cash" onChange={(e) => setReason(e.target.value)} />
              {figures ? (
                <SummaryBox label="Difference">
                  <AmountList>
                    <AmountRow label="Expected cash">{rupees(figures.expected)}</AmountRow>
                    <AmountRow label="Difference to the count">{rupees(figures.difference)}</AmountRow>
                  </AmountList>
                </SummaryBox>
              ) : null}
              {general ? <Note tone="error">{general}</Note> : null}
              <Button variant="primary" size="big" busy={busy} onClick={() => void close()}>
                Close the day
              </Button>
              <Hint>Closing locks the day: payments, refunds, expenses and cancels for it are refused until an administrator reopens it.</Hint>
            </>
          ) : null}
          {closed && day.can.reopen ? <Button onClick={() => setReopening(true)}>Reopen</Button> : null}
        </div>
      </CardBody>
      {reopening && closed ? (
        <ReasonDialog
          title="Reopen the day"
          submitLabel="Reopen the day"
          emptyMessage="Enter the reason for reopening."
          onClose={() => setReopening(false)}
          onSubmit={async (why) => {
            await write.send('POST', `/billing/day-close/${closed.id}/reopen`, { version: closed.version, reason: why })
            await client.invalidateQueries({ queryKey: keys.all })
            setReopening(false)
          }}
        >
          <Hint>The close is kept as history. Close the day again once the figures are right.</Hint>
        </ReasonDialog>
      ) : null}
    </Card>
  )
}

function Transactions({ rows }: { rows: DayTransaction[] }) {
  return (
    <Card>
      <CardHead title="Transactions of the day" />
      {rows.length === 0 ? (
        <EmptyState title="No transactions" icon="list">
          Payments, refunds, cancels and expenses of this day appear here.
        </EmptyState>
      ) : (
        <DataTable
          label="Transactions of the day"
          rows={rows}
          rowKey={(t) => `${t.kind}-${t.id}`}
          columns={[
            { key: 'time', header: 'Time', cell: (t) => formatTime(t.at) },
            { key: 'kind', header: 'Kind', cell: (t) => KIND_TEXT[t.kind] ?? t.kind },
            { key: 'number', header: 'Number', cell: (t) => t.number ?? t.bill_number ?? t.expense_head ?? '' },
            { key: 'patient', header: 'Patient', cell: (t) => t.patient?.full_name ?? '' },
            { key: 'modes', header: 'Modes', cell: (t) => t.modes.join(', ') },
            { key: 'amount', header: 'Amount', align: 'right', cell: (t) => rupees(t.amount) },
          ]}
        />
      )}
    </Card>
  )
}
