import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot, CardHead } from '../../components/ui/Card'
import { SummaryBox } from '../../components/ui/Detail'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { MoneyInput } from '../../components/ui/MoneyInput'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextArea, TextField } from '../../components/ui/TextField'
import { TotalsBox } from '../../components/ui/TotalsBox'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { NotFoundPage } from '../home/NotFoundPage'
import { JourneyFormDialog } from '../journeys/JourneyFormDialog'
import { PERMISSION as JOURNEY_RIGHT, useActiveJourneys, useJourneyOptions } from '../journeys/journeysApi'
import { useDebounced } from '../reception/receptionApi'
import { keys, useBill, useBillingOptions, type BillDetail, type BillingOptions, type PatientLink, type Preview, type VisitsPage } from './billingApi'
import { rupees } from '../../lib/money'
import { useWrite } from './useWrite'
import { hand, printPath, recordPrint } from './prints/printsApi'

// New procedure bill, and the edit of an unpaid one (PRD #95 req. 3, 5 to 8, 13; prototype PAGES.billing has no screen for
// it). Reception picks procedures, journeys, quantity, entry and a discount per line. The totals come from the server's
// preview and are shown as sent; nothing is added up here (inv#10).

type Kind = 'none' | 'percent' | 'amount' | 'corporate'
type LineState = { key: number; procedure: string; journey: string; quantity: string; entry: 'exclusive' | 'inclusive'; kind: Kind; pct: string; amount: string; corp: string; comment: string }
type LineErrors = Partial<Record<'procedure' | 'journey' | 'quantity' | 'discount' | 'other', string>>

const QUANTITY = /^\d{1,9}(\.\d{1,3})?$/
const emptyLine = (key: number): LineState => ({ key, procedure: '', journey: '', quantity: '1', entry: 'exclusive', kind: 'none', pct: '', amount: '', corp: '', comment: '' })

/** The request line of a line on the screen: only what the line asks for, amounts as text. */
function requestLine(l: LineState): Record<string, unknown> {
  const out: Record<string, unknown> = { procedure_master_id: Number(l.procedure), quantity: l.quantity, entry_mode: l.entry }
  if (l.journey) out.journey_id = Number(l.journey)
  if (l.kind === 'percent' && l.pct) out.discount_pct = l.pct
  if (l.kind === 'amount' && l.amount) out.discount_amount = l.amount
  if (l.kind === 'corporate' && l.corp) out.corporate_discount_id = Number(l.corp)
  if (l.comment.trim()) out.comment = l.comment.trim()
  return out
}

const FIELD_OF: Record<string, keyof LineErrors> = {
  procedure_master_id: 'procedure', journey_id: 'journey', quantity: 'quantity', discount: 'discount', discount_pct: 'discount', discount_amount: 'discount', corporate_discount_id: 'discount',
}

/** The refusal of a request read per line (``lines.N.field``), the payment head and the reason; the rest is general. */
function readError(err: unknown): { lines: Record<number, LineErrors>; head?: string; reason?: string; general?: string } {
  if (!(err instanceof ApiError)) return { lines: {}, general: err ? 'Something went wrong. Try again.' : undefined }
  const found = /^lines\.(\d+)\.?(.*)$/.exec(err.field ?? '')
  if (found) return { lines: { [Number(found[1])]: { [FIELD_OF[found[2] ?? ''] ?? 'other']: err.message } } }
  if (err.field === 'payment_head_id') return { lines: {}, head: err.message }
  if (err.field === 'reason') return { lines: {}, reason: err.message }
  return { lines: {}, general: err.message }
}

function lineFrom(bill: BillDetail, key: number, index: number): LineState {
  const l = bill.lines[index]!
  const kind: Kind = l.corporate_discount_id !== null ? 'corporate' : l.discount_pct !== null ? 'percent' : /[1-9]/.test(l.discount) ? 'amount' : 'none'
  return {
    key,
    procedure: l.procedure_master_id === null ? '' : String(l.procedure_master_id),
    journey: l.journey_id === null ? '' : String(l.journey_id),
    quantity: l.quantity,
    entry: l.entry_mode === 'inclusive' ? 'inclusive' : 'exclusive',
    kind,
    pct: l.discount_pct ?? '',
    amount: kind === 'amount' ? l.discount : '',
    corp: l.corporate_discount_id === null ? '' : String(l.corporate_discount_id),
    comment: l.comment ?? '',
  }
}

/** ?bill= is the edit of a bill and needs billing.edit; ?visit= is a new bill and needs billing.create. */
export function NewProcedureBillPage() {
  const [params] = useSearchParams()
  const { can } = useAuth()
  const billId = Number(params.get('bill') ?? 0)
  if (billId > 0) return can('billing.edit') ? <EditEntry billId={billId} /> : <NotFoundPage />
  return can('billing.create') ? <NewEntry visitId={Number(params.get('visit') ?? 0)} date={params.get('date')} /> : <NotFoundPage />
}

/** The visit of the day wherever it is in the paged list: pages are read until it is found. */
function useVisitOfDay(visitId: number, date: string | null) {
  return useQuery({
    queryKey: ['billing', 'visit-of-day', visitId, date],
    queryFn: async () => {
      for (let page = 1; ; page++) {
        const read = await api<VisitsPage>(`/billing/visits${date ? `?date=${date}&page=${page}` : `?page=${page}`}`)
        const found = read.items.find((v) => v.id === visitId)
        if (found) return { visit: found, date: read.date }
        if (read.items.length === 0 || page * read.page_size >= read.total) return null
      }
    },
    staleTime: 0,
  })
}

function NewEntry({ visitId, date }: { visitId: number; date: string | null }) {
  const found = useVisitOfDay(visitId, date)
  if (found.isPending) return <LoadingState label="Loading the visit…" />
  if (found.isError) return <ErrorState message={found.error.message} onRetry={() => void found.refetch()} />
  if (!found.data) return <ErrorState title="Visit not found" message="This visit was not found for the day." />
  const { visit } = found.data
  return <Form patient={visit.patient} visitId={visit.id} visitLabel={`Visit ${visit.visit_number} · ${visit.doctor.name} · ${formatDate(found.data.date)}`} />
}

function EditEntry({ billId }: { billId: number }) {
  const bill = useBill(billId)
  if (bill.isPending) return <LoadingState label="Loading the bill…" />
  if (bill.isError) return <ErrorState message={bill.error.message} onRetry={() => void bill.refetch()} />
  const b = bill.data
  if (b.kind !== 'procedure' || !b.patient || !b.visit) return <ErrorState title="This bill cannot be edited here" message="Only a procedure bill of a visit is edited on this screen." />
  return <Form patient={b.patient} visitId={b.visit.id} visitLabel={`Bill ${b.bill_number} · visit ${b.visit.visit_number}`} edit={b} />
}

function Form({ patient, visitId, visitLabel, edit }: { patient: PatientLink; visitId: number; visitLabel: string; edit?: BillDetail }) {
  const options = useBillingOptions()
  if (options.isPending) return <LoadingState label="Loading the form…" />
  if (options.isError) return <ErrorState message={options.error.message} onRetry={() => void options.refetch()} />
  return <FormBody options={options.data} patient={patient} visitId={visitId} visitLabel={visitLabel} edit={edit} />
}

function FormBody({ options, patient, visitId, visitLabel, edit }: { options: BillingOptions; patient: PatientLink; visitId: number; visitLabel: string; edit?: BillDetail }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const write = useWrite()
  const counter = useRef(edit ? edit.lines.length : 1)
  const [lines, setLines] = useState<LineState[]>(() => (edit && edit.lines.length > 0 ? edit.lines.map((_, i) => lineFrom(edit, i, i)) : [emptyLine(0)]))
  const [find, setFind] = useState('')
  const [head, setHead] = useState(edit?.payment_head ? String(edit.payment_head.id) : '')
  const [reason, setReason] = useState('')
  const [local, setLocal] = useState<{ lines: Record<number, LineErrors>; head?: string; reason?: string }>({ lines: {} })
  const [saveError, setSaveError] = useState<unknown>(null)
  const [busy, setBusy] = useState<'save' | 'print' | null>(null)
  const { can } = useAuth()
  const [starting, setStarting] = useState(false)
  const journeySetup = useJourneyOptions(starting)
  const journeys = useActiveJourneys(options.journeys_enabled ? patient.id : null, options.journeys_enabled ? options.branch_id : null)

  const ready = lines.every((l) => l.procedure !== '' && QUANTITY.test(l.quantity))
  // An edit previews at the bill's own date through the bill's own route; a new bill through the general one.
  const previewPath = edit ? `/billing/bills/${edit.id}/preview` : '/billing/bills/preview'
  const body = JSON.stringify(edit ? { ...(head ? { payment_head_id: Number(head) } : {}), lines: lines.map(requestLine) } : { visit_id: visitId, lines: lines.map(requestLine) })
  const settled = useDebounced(body)
  const preview = useQuery({
    queryKey: ['billing', 'preview', previewPath, settled],
    queryFn: () => api<Preview>(previewPath, { json: JSON.parse(settled) }),
    enabled: ready && settled === body,
    retry: false,
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
  // The totals on screen belong to the lines before the last change until the server answers for these ones.
  const outdated = preview.data !== undefined && (settled !== body || preview.isPlaceholderData)

  const shown = readError(saveError ?? (preview.isError ? preview.error : null))
  const errorOf = (index: number): LineErrors => ({ ...shown.lines[index], ...local.lines[index] })
  const change = (key: number, patch: Partial<LineState>) => {
    setSaveError(null)
    setLocal({ lines: {} })
    setLines((all) => all.map((l) => (l.key === key ? { ...l, ...patch } : l)))
  }
  const journeyOptions = journeys.data?.items ?? []

  async function save(print: boolean) {
    const problems: Record<number, LineErrors> = {}
    lines.forEach((l, i) => {
      if (!l.procedure) problems[i] = { procedure: 'Choose the procedure.' }
      else if (!QUANTITY.test(l.quantity)) problems[i] = { quantity: 'Enter the quantity as a number.' }
    })
    const headProblem = options.payment_head_required && !head ? 'Choose the payment head.' : undefined
    const reasonProblem = edit && !reason.trim() ? 'Enter the reason for the edit.' : undefined
    setLocal({ lines: problems, head: headProblem, reason: reasonProblem })
    if (Object.keys(problems).length > 0 || headProblem || reasonProblem) return
    setBusy(print ? 'print' : 'save')
    setSaveError(null)
    try {
      const requestLines = lines.map(requestLine)
      const out = edit
        ? await write.send<{ id: number }>('PUT', `/billing/bills/${edit.id}`, { version: edit.version, reason: reason.trim(), ...(head ? { payment_head_id: Number(head) } : {}), lines: requestLines })
        : await write.send<{ id: number }>('POST', '/billing/bills/procedure', { visit_id: visitId, ...(head ? { payment_head_id: Number(head) } : {}), lines: requestLines })
      void client.invalidateQueries({ queryKey: keys.all })
      if (print) {
        try {
          const data = await recordPrint('procedure_bill', out.id, 'print')
          hand('procedure_bill', out.id, data)
          void navigate(printPath('procedure_bill', out.id, data.copy_number, 'print'))
          return
        } catch {
          // The bill is saved; its page offers Print again.
        }
      }
      void navigate(`/reception/billing/bills/${out.id}`)
    } catch (err) {
      setSaveError(err)
    } finally {
      setBusy(null)
    }
  }

  const visible = (selected: string) => options.procedures.filter((p) => String(p.id) === selected || p.name.toLowerCase().includes(find.trim().toLowerCase()))
  const totals = preview.data
  return (
    <>
      <PageHeader title={edit ? 'Edit procedure bill' : 'New procedure bill'} description={`${patient.full_name} · ${patient.patient_number} · ${visitLabel}`} />
      <Card>
        <CardHead
          title="Procedures"
          actions={
            options.journeys_enabled && can(JOURNEY_RIGHT.create) ? (
              <Button size="sm" onClick={() => setStarting(true)}>
                Start a journey
              </Button>
            ) : null
          }
        />
        <CardBody>
          <div className="flex flex-col gap-4">
            <TextField label="Find a procedure" type="search" autoComplete="off" value={find} onChange={(e) => setFind(e.target.value)} hint="Narrows the procedure lists below" />
            {lines.map((l, i) => {
              const errors = errorOf(i)
              const lineTotal = totals?.lines[i]
              return (
                <SummaryBox key={l.key} label={`Line ${i + 1}`}>
                  <div className="grid gap-3 md:grid-cols-3">
                    <Select
                      label="Procedure"
                      value={l.procedure}
                      error={errors.procedure}
                      onChange={(e) => change(l.key, { procedure: e.target.value })}
                      options={[{ value: '', label: 'Choose the procedure' }, ...visible(l.procedure).map((p) => ({ value: p.id, label: p.name }))]}
                    />
                    {options.journeys_enabled ? (
                      <Select
                        label="Journey"
                        value={l.journey}
                        error={errors.journey}
                        hint={journeys.isError ? journeys.error.message : journeys.isSuccess && journeyOptions.length === 0 ? 'The patient has no active treatment journey. A doctor starts one first.' : undefined}
                        onChange={(e) => change(l.key, { journey: e.target.value })}
                        options={[
                          { value: '', label: 'Choose the journey' },
                          ...journeyOptions.map((j) => ({ value: j.id, label: `${j.label}${j.doctor ? ` · ${j.doctor}` : ''} · since ${formatDate(j.start_date)}` })),
                        ]}
                      />
                    ) : null}
                    <TextField label="Quantity" inputMode="decimal" value={l.quantity} error={errors.quantity} onChange={(e) => change(l.key, { quantity: e.target.value.replace(/[^\d.]/g, '') })} />
                    <Select
                      label="Entry"
                      value={l.entry}
                      onChange={(e) => change(l.key, { entry: e.target.value as LineState['entry'] })}
                      options={[
                        { value: 'exclusive', label: 'Rate excludes GST' },
                        { value: 'inclusive', label: 'Rate includes GST' },
                      ]}
                    />
                    <Select
                      label="Discount"
                      value={l.kind}
                      error={l.kind === 'none' ? errors.discount : undefined}
                      onChange={(e) => change(l.key, { kind: e.target.value as Kind })}
                      options={[
                        { value: 'none', label: 'None' },
                        { value: 'percent', label: 'Percent' },
                        { value: 'amount', label: 'Amount' },
                        ...(options.corporate_discounts.length > 0 ? [{ value: 'corporate', label: 'Corporate' }] : []),
                      ]}
                    />
                    {l.kind === 'percent' ? (
                      <TextField
                        label="Discount percent"
                        inputMode="decimal"
                        value={l.pct}
                        hint={`Your limit is ${options.discount_limit}%`}
                        error={errors.discount}
                        onChange={(e) => /^\d{0,3}(\.\d{0,3})?$/.test(e.target.value) && change(l.key, { pct: e.target.value })}
                      />
                    ) : null}
                    {l.kind === 'amount' ? <MoneyInput label="Discount amount" value={l.amount} error={errors.discount} onChange={(v) => change(l.key, { amount: v })} /> : null}
                    {l.kind === 'corporate' ? (
                      <Select
                        label="Corporate discount"
                        value={l.corp}
                        error={errors.discount}
                        onChange={(e) => change(l.key, { corp: e.target.value })}
                        options={[{ value: '', label: 'Choose the scheme' }, ...options.corporate_discounts.map((c) => ({ value: c.id, label: c.name }))]}
                      />
                    ) : null}
                    <TextField label="Comment" value={l.comment} maxLength={500} onChange={(e) => change(l.key, { comment: e.target.value })} />
                  </div>
                  {errors.other ? <Note tone="error">{errors.other}</Note> : null}
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <Hint>{lineTotal ? `Line total ${rupees(lineTotal.amount)}` : 'Line total shows when the line is complete.'}</Hint>
                    {lines.length > 1 ? (
                      <Button size="sm" variant="danger" aria-label={`Remove line ${i + 1}`} onClick={() => setLines((all) => all.filter((x) => x.key !== l.key))}>
                        Remove line
                      </Button>
                    ) : null}
                  </div>
                </SummaryBox>
              )
            })}
            <div>
              <Button icon="plus" onClick={() => setLines((all) => [...all, emptyLine(counter.current++)])}>
                Add line
              </Button>
            </div>
            {options.payment_heads.length > 0 ? (
              <Select
                label="Payment head"
                required={options.payment_head_required}
                value={head}
                error={local.head ?? shown.head}
                onChange={(e) => {
                  setHead(e.target.value)
                  setLocal((x) => ({ ...x, head: undefined }))
                }}
                options={[{ value: '', label: 'Choose the payment head' }, ...options.payment_heads.map((h) => ({ value: h.id, label: h.name }))]}
              />
            ) : null}
            {edit ? <TextArea label="Reason for the edit" required value={reason} maxLength={500} error={local.reason ?? shown.reason} onChange={(e) => setReason(e.target.value)} /> : null}
            {outdated ? <Hint>{ready ? 'Working out the new totals…' : 'Complete every line to see the new totals.'}</Hint> : null}
            {totals ? (
              <TotalsBox
                label="Bill totals"
                rows={[
                  { label: 'Gross', amount: totals.gross },
                  { label: 'Discount', amount: totals.discount },
                  { label: 'Taxable', amount: totals.taxable },
                  { label: 'CGST', amount: totals.cgst },
                  { label: 'SGST', amount: totals.sgst },
                  ...(/[1-9]/.test(totals.igst) ? [{ label: 'IGST', amount: totals.igst }] : []),
                  ...(/[1-9]/.test(totals.cess) ? [{ label: 'Cess', amount: totals.cess }] : []),
                ]}
                roundOff={totals.round_off}
                total={totals.total}
                totalLabel="Total to pay"
                words={totals.total_in_words}
              />
            ) : (
              <Hint>{preview.isFetching ? 'Working out the totals…' : 'Choose a procedure on each line to see the totals.'}</Hint>
            )}
            {shown.general ? <Note tone="error">{shown.general}</Note> : null}
          </div>
        </CardBody>
        <CardFoot>
          <Button onClick={() => void navigate(-1)}>Back</Button>
          <Button busy={busy === 'save'} disabled={busy !== null} onClick={() => void save(false)}>
            Save
          </Button>
          <Button variant="primary" busy={busy === 'print'} disabled={busy !== null} onClick={() => void save(true)}>
            Save and print
          </Button>
        </CardFoot>
      </Card>
      {starting && journeySetup.isError ? (
        <Note tone="error">
          The journey form could not be loaded: {journeySetup.error.message}{' '}
          <Button size="sm" onClick={() => void journeySetup.refetch()}>Try again</Button>
        </Note>
      ) : null}
      {starting && journeySetup.data ? (
        <JourneyFormDialog
          target={{ kind: 'start', patientId: patient.id }}
          options={journeySetup.data}
          onClose={() => setStarting(false)}
          onDone={(result) => {
            setStarting(false)
            // One action for the whole form: the new journey goes on the lines that have no journey yet.
            const id = (result as { journey?: { id?: number } } | undefined)?.journey?.id
            void journeys.refetch().then(() => {
              if (typeof id !== 'number') return
              // As a change by hand: a refusal shown on a line belongs to the lines before it.
              setSaveError(null)
              setLocal({ lines: {} })
              setLines((all) => all.map((l) => (l.journey === '' ? { ...l, journey: String(id) } : l)))
            })
          }}
        />
      ) : null}
    </>
  )
}
