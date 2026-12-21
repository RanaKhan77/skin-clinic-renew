import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot, CardHead } from '../../components/ui/Card'
import { LineGrid } from '../../components/ui/LineGrid'
import { MoneyText } from '../../components/ui/MoneyText'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { TotalsPanel } from '../../components/ui/TotalsPanel'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { useDebounced } from '../reception/receptionApi'
import { useRequestId } from '../reception/idempotency'
import { formatQuantity, isDecimal, keys, usePharmacyOptions, usePreviousPurchase, type Invoice, type Options, type Preview } from './pharmacyApi'

// Pharmacy › Purchases, New supplier invoice (PRD #86 req. 2, 7; REQ-PHA-007, VR-042; tech spec §Supplier invoice, §Screens):
// the supplier's bill line by line. The GST rate is the item master's and is shown, never typed; the totals, the split of
// GST and the rounding are the server's preview (this screen adds nothing up). Saving raises each line's batch by the
// quantity plus the free quantity. There is no draft: the form is held here until it is saved.

type Line = {
  key: number
  medicine_id: string
  batch_number: string
  expiry: string
  quantity: string
  free_quantity: string
  rate: string
  mrp: string
  discount_pct: string
}
type Header = {
  supplier_id: string
  invoice_number: string
  invoice_date: string
  delivery_number: string
  delivery_date: string
  purchase_type_id: string
}
type Errors = Record<string, string>

let nextKey = 1
const blankLine = (): Line => ({ key: nextKey++, medicine_id: '', batch_number: '', expiry: '', quantity: '', free_quantity: '', rate: '', mrp: '', discount_pct: '' })
const blankHeader = (today: string): Header => ({ supplier_id: '', invoice_number: '', invoice_date: today, delivery_number: '', delivery_date: '', purchase_type_id: '' })

const COLUMNS = [
  { key: 'item', header: 'Item', width: 'min-w-[210px]' },
  { key: 'batch', header: 'Batch', width: 'min-w-[110px]' },
  { key: 'expiry', header: 'Expiry', width: 'min-w-[150px]' },
  { key: 'quantity', header: 'Qty', width: 'min-w-[80px]' },
  { key: 'free', header: 'Free', width: 'min-w-[80px]' },
  { key: 'rate', header: 'Rate', width: 'min-w-[90px]' },
  { key: 'mrp', header: 'MRP', width: 'min-w-[90px]' },
  { key: 'discount', header: 'Disc %', width: 'min-w-[80px]' },
  { key: 'gst', header: 'GST', align: 'right' as const },
  { key: 'amount', header: 'Amount', align: 'right' as const, width: 'min-w-[100px]' },
]

function body(h: Header, lines: Line[]) {
  return {
    supplier_id: Number(h.supplier_id),
    invoice_number: h.invoice_number.trim(),
    invoice_date: h.invoice_date,
    ...(h.delivery_number.trim() ? { delivery_number: h.delivery_number.trim() } : {}),
    ...(h.delivery_date ? { delivery_date: h.delivery_date } : {}),
    ...(h.purchase_type_id ? { purchase_type_id: Number(h.purchase_type_id) } : {}),
    lines: lines.map((l) => ({
      medicine_id: Number(l.medicine_id),
      batch_number: l.batch_number.trim(),
      expiry: l.expiry,
      quantity: l.quantity.trim(),
      free_quantity: l.free_quantity.trim() || '0',
      rate: l.rate.trim(),
      mrp: l.mrp.trim(),
      discount_pct: l.discount_pct.trim() || '0',
    })),
  }
}

/** What is missing or not a number, by the field names the server uses (``lines[0].batch_number``). */
function problems(h: Header, lines: Line[]): Errors {
  const found: Errors = {}
  if (!h.supplier_id) found.supplier_id = 'Choose the supplier'
  if (!h.invoice_number.trim()) found.invoice_number = 'Enter the supplier invoice number'
  if (!h.invoice_date) found.invoice_date = 'Enter the invoice date'
  lines.forEach((l, i) => {
    const f = `lines[${i}]`
    if (!l.medicine_id) found[`${f}.medicine_id`] = 'Choose the item'
    if (!l.batch_number.trim()) found[`${f}.batch_number`] = 'Enter the batch number'
    if (!l.expiry) found[`${f}.expiry`] = 'Enter the expiry'
    for (const [field, label, text, optional] of [
      ['quantity', 'the quantity', l.quantity, false],
      ['free_quantity', 'the free quantity', l.free_quantity, true],
      ['rate', 'the rate', l.rate, false],
      ['mrp', 'the MRP', l.mrp, false],
      ['discount_pct', 'the discount', l.discount_pct, true],
    ] as const) {
      if (optional && !text.trim()) continue
      if (!text.trim()) found[`${f}.${field}`] = `Enter ${label}`
      else if (!isDecimal(text)) found[`${f}.${field}`] = 'Enter a number'
    }
  })
  return found
}

const complete = (h: Header, lines: Line[]) => Object.keys(problems(h, lines)).length === 0

export function PurchaseEntry({ onSaved }: { onSaved: (invoice: Invoice) => void }) {
  const options = usePharmacyOptions()
  if (options.isPending)
    return (
      <Card>
        <CardHead title="New supplier invoice" />
        <LoadingState label="Loading the choices…" />
      </Card>
    )
  if (options.isError)
    return (
      <Card>
        <CardHead title="New supplier invoice" />
        <CardBody>
          <Note tone="error">{options.error.message}</Note>
        </CardBody>
      </Card>
    )
  return <EntryForm options={options.data} onSaved={onSaved} />
}

function EntryForm({ options, onSaved }: { options: Options; onSaved: (invoice: Invoice) => void }) {
  const { branch } = useAuth()
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [header, setHeader] = useState<Header>(() => blankHeader(options.today))
  const [lines, setLines] = useState<Line[]>(() => [blankLine()])
  const [active, setActive] = useState(0)
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState<string | null>(null)

  const payload = body(header, lines)
  const ready = complete(header, lines)
  const settled = useDebounced(JSON.stringify(payload), 300)
  const preview = useQuery({
    queryKey: ['pharmacy', 'preview', branch?.id, settled],
    queryFn: () => api<Preview>('/pharmacy/purchases/preview', { json: JSON.parse(settled) }),
    enabled: ready && settled === JSON.stringify(payload),
    retry: false,
    staleTime: 0,
  })
  const previewError = preview.error instanceof ApiError ? preview.error : null
  const fieldError = (field: string): string | undefined => errors[field] ?? (previewError?.field === field ? previewError.message : undefined)

  const focused = lines[active]
  const medicineId = focused?.medicine_id ? Number(focused.medicine_id) : null
  const previous = usePreviousPurchase(medicineId, true)
  const item = options.medicines.find((m) => m.id === medicineId)

  const save = useMutation({
    mutationFn: () => api<{ invoice: Invoice }>('/pharmacy/purchases', { json: payload, idempotencyKey: request.idFor(payload) }),
    onSuccess: ({ invoice }) => {
      request.forget()
      setHeader(blankHeader(options.today))
      setLines([blankLine()])
      setActive(0)
      setErrors({})
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onSaved(invoice)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      const known = err.field && (/^lines\[\d+\]\.\w+$/.test(err.field) || err.field in header)
      if (known && err.field) setErrors({ [err.field]: err.message })
      else setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    const found = problems(header, lines)
    setErrors(found)
    if (Object.keys(found).length === 0) save.mutate()
  }

  const setH = (patch: Partial<Header>) => {
    setHeader((h) => ({ ...h, ...patch }))
    setErrors({})
  }
  const setLine = (i: number, patch: Partial<Line>) => {
    setLines((rows) => rows.map((r, k) => (k === i ? { ...r, ...patch } : r)))
    setErrors({})
  }
  const supplier = options.suppliers.find((s) => String(s.id) === header.supplier_id)
  const totals = preview.data?.totals
  const inter = preview.data?.gst_mode === 'inter'

  const text = (i: number, field: keyof Line, label: string, extra: { type?: string; inputMode?: 'decimal' } = {}) => (
    <TextField
      hideLabel
      label={`${label}, line ${i + 1}`}
      value={lines[i]![field] as string}
      error={fieldError(`lines[${i}].${field}`)}
      onChange={(e) => setLine(i, { [field]: e.target.value })}
      {...extra}
    />
  )

  return (
    <Card>
      <CardHead title="New supplier invoice" />
      <CardBody className="flex flex-col gap-4">
        {error ? <Note tone="error">{error}</Note> : null}
        {previewError && !previewError.field ? <Note tone="error">{previewError.message}</Note> : null}
        <div className="grid gap-3 md:grid-cols-4">
          <Select
            label="Supplier"
            required
            className="md:col-span-2"
            value={header.supplier_id}
            error={fieldError('supplier_id')}
            hint={supplier ? (supplier.credit_days ? `${supplier.credit_days} days credit` : 'No credit period') : undefined}
            onChange={(e) => setH({ supplier_id: e.target.value })}
            options={[{ value: '', label: 'Choose…' }, ...options.suppliers.map((s) => ({ value: s.id, label: s.name }))]}
          />
          <TextField
            label="Invoice number"
            required
            value={header.invoice_number}
            error={fieldError('invoice_number')}
            onChange={(e) => setH({ invoice_number: e.target.value })}
          />
          <TextField
            label="Invoice date"
            type="date"
            required
            max={options.today}
            value={header.invoice_date}
            error={fieldError('invoice_date')}
            onChange={(e) => setH({ invoice_date: e.target.value })}
          />
          <TextField label="Delivery note number" value={header.delivery_number} error={fieldError('delivery_number')} onChange={(e) => setH({ delivery_number: e.target.value })} />
          <TextField label="Delivery note date" type="date" value={header.delivery_date} error={fieldError('delivery_date')} onChange={(e) => setH({ delivery_date: e.target.value })} />
          {options.purchase_types.length > 0 ? (
            <Select
              label="Purchase type"
              value={header.purchase_type_id}
              error={fieldError('purchase_type_id')}
              onChange={(e) => setH({ purchase_type_id: e.target.value })}
              options={[{ value: '', label: '—' }, ...options.purchase_types.map((t) => ({ value: t.id, label: t.name }))]}
            />
          ) : null}
        </div>
      </CardBody>
      <LineGrid
        label="Invoice lines"
        columns={COLUMNS}
        rows={lines}
        rowKey={(l) => l.key}
        onActiveRow={setActive}
        onAdd={() => setLines((rows) => [...rows, blankLine()])}
        onRemove={(i) => {
          setLines((rows) => rows.filter((_, k) => k !== i))
          setActive(0)
          setErrors({})
        }}
        removeLabel={(i) => `Remove line ${i + 1}`}
        cell={(l, i, column) => {
          switch (column) {
            case 'item':
              return (
                <Select
                  hideLabel
                  label={`Item, line ${i + 1}`}
                  value={l.medicine_id}
                  error={fieldError(`lines[${i}].medicine_id`)}
                  onChange={(e) => setLine(i, { medicine_id: e.target.value })}
                  options={[
                    { value: '', label: 'Choose…' },
                    ...options.medicines.map((m) => ({ value: m.id, label: `${m.name}${m.kind === 'consumable' ? ' · consumable' : ''}` })),
                  ]}
                />
              )
            case 'batch':
              return text(i, 'batch_number', 'Batch')
            case 'expiry':
              return text(i, 'expiry', 'Expiry', { type: 'date' })
            case 'quantity':
              return text(i, 'quantity', 'Quantity', { inputMode: 'decimal' })
            case 'free':
              return text(i, 'free_quantity', 'Free quantity', { inputMode: 'decimal' })
            case 'rate':
              return text(i, 'rate', 'Rate', { inputMode: 'decimal' })
            case 'mrp':
              return text(i, 'mrp', 'MRP', { inputMode: 'decimal' })
            case 'discount':
              return text(i, 'discount_pct', 'Discount %', { inputMode: 'decimal' })
            case 'gst': {
              const pct = options.medicines.find((m) => String(m.id) === l.medicine_id)?.gst_pct
              return <span aria-label={`GST %, line ${i + 1}`}>{pct ? `${formatQuantity(pct)}%` : '—'}</span>
            }
            default:
              return (
                <span aria-label={`Amount, line ${i + 1}`}>
                  <MoneyText value={preview.data?.lines[i]?.amount} />
                </span>
              )
          }
        }}
      />
      <CardBody className="grid gap-4 md:grid-cols-2">
        <section aria-label="Previous purchase">
          {medicineId === null ? (
            <Hint>Choose an item to see its previous purchase.</Hint>
          ) : previous.isPending ? (
            <Hint>Looking for the previous purchase…</Hint>
          ) : previous.data?.previous ? (
            <Note tone="info">
              Previous purchase of {item?.name ?? 'this item'}: {previous.data.previous.supplier_name}, {formatDate(previous.data.previous.invoice_date)}, rate{' '}
              <MoneyText value={previous.data.previous.rate} />, MRP <MoneyText value={previous.data.previous.mrp} />, batch {previous.data.previous.batch_number}.
            </Note>
          ) : (
            <Hint>No earlier purchase of this item at this branch.</Hint>
          )}
        </section>
        <div className="flex justify-end">
          {totals ? (
            <TotalsPanel
              label="Invoice totals"
              lines={[
                { label: 'Gross', value: totals.gross },
                { label: 'Discount', value: totals.discount },
                { label: 'Taxable', value: totals.taxable },
                ...(inter
                  ? [{ label: 'IGST', value: totals.igst }]
                  : [
                      { label: 'CGST', value: totals.cgst },
                      { label: 'SGST', value: totals.sgst },
                    ]),
                { label: 'Round-off', value: totals.round_off },
              ]}
              total={{ label: 'Total', value: totals.grand_total }}
            />
          ) : (
            <Hint>{preview.isFetching ? 'Working out the totals…' : 'Complete the lines to see the totals.'}</Hint>
          )}
        </div>
      </CardBody>
      <CardFoot>
        <Hint className="mr-auto self-center">
          The due date comes from the supplier&apos;s credit period. Free quantity is added to stock at no cost.
        </Hint>
        <Button variant="primary" busy={save.isPending} onClick={submit}>
          Save invoice and add stock
        </Button>
      </CardFoot>
    </Card>
  )
}
