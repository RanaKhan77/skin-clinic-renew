// Shapes and reads of the pharmacy API (backend/app/modules/pharmacy: routes, reads, ledger), for Pharmacy › Purchases,
// Stock and Suppliers (F-14-T6). Money and quantities are decimal strings: they are shown as they come and never turned
// into floating-point numbers; the totals shown are the server's.
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import type { Tone } from '../../components/ui/Misc'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatMoney, fromPaise, toPaise } from '../../lib/money'

export const PERMISSION = {
  view: 'pharmacy.view',
  manage: 'pharmacy.purchases.manage',
  cancel: 'pharmacy.purchases.cancel',
  adjust: 'pharmacy.stock.adjust',
  pay: 'pharmacy.suppliers.pay',
} as const

export type Options = {
  branch: { id: number; name: string; kind: string; state_id: number | null }
  today: string
  expiry_alert_days: number
  dead_stock_days: number
  suppliers: { id: number; name: string; state_id: number | null; credit_days: number | null }[]
  medicines: {
    id: number
    item_code: string | null
    name: string
    kind: 'medicine' | 'consumable' | 'retail'
    gst_pct: string | null
    hsn_code: string | null
    reorder_level: string | null
  }[]
  payment_modes: { id: number; name: string }[]
  reasons: { id: number; name: string; direction: 'in' | 'out' | 'both' }[]
  purchase_types: { id: number; name: string }[]
}

export type Totals = {
  gross: string
  discount: string
  taxable: string
  cgst: string
  sgst: string
  igst: string
  freight: string
  round_off: string
  grand_total: string
}
export type InvoiceStatus = 'due' | 'overdue' | 'part_paid' | 'paid' | 'cancelled' | 'saved'

export type InvoiceRow = {
  id: number
  branch_id: number
  entry_number: string
  invoice_number: string
  invoice_date: string
  due_date: string | null
  grand_total: string
  outstanding: string
  status: InvoiceStatus
  supplier_id: number
  supplier_name: string
  lines?: number
}
export type InvoiceList = { items: InvoiceRow[]; total: number; page: number; page_size: number }

export type InvoiceLine = {
  id: number
  line_no: number
  medicine_id: number
  medicine_batch_id: number
  item_name: string
  hsn_code: string | null
  batch_number: string
  expiry: string
  quantity: string
  free_quantity: string
  rate: string
  mrp: string
  discount_pct: string
  gst_pct: string
  gross: string
  discount_amount: string
  taxable: string
  cgst: string
  sgst: string
  igst: string
  amount: string
}
export type Invoice = {
  id: number
  version: number
  entry_number: string
  supplier_id: number
  supplier_name: string
  invoice_number: string
  invoice_date: string
  delivery_number: string | null
  delivery_date: string | null
  gst_mode: 'intra' | 'inter'
  due_date: string | null
  status: 'saved' | 'cancelled'
  notes: string | null
  cancelled_reason: string | null
  totals: Totals
  lines: InvoiceLine[]
  outstanding?: string
  display_status?: InvoiceStatus
}
export type ReturnRow = {
  id: number
  version: number
  return_number: string
  supplier_id: number
  supplier_name: string
  supplier_invoice_id: number
  entry_number: string
  invoice_number: string
  supplier_invoice_line_id: number
  medicine_batch_id: number
  item_name: string
  batch_number: string
  quantity: string
  total: string
  applied_amount: string
  on_account: string
  reason: string
  returned_on: string
}
export type InvoiceDetail = {
  invoice: Invoice
  returns: ReturnRow[]
  allocations: { id: number; payment_id: number; payment_number: string; paid_on: string; amount: string; is_active: boolean }[]
}
export type Preview = {
  supplier_id: number
  gst_mode: 'intra' | 'inter'
  due_date: string | null
  totals: Totals
  lines: Pick<InvoiceLine, 'line_no' | 'gst_pct' | 'amount'>[]
}
export type Previous = {
  previous: {
    invoice_id: number
    entry_number: string
    invoice_date: string
    supplier_name: string
    batch_number: string
    rate: string
    mrp: string
    discount_pct: string
  } | null
}

export type Batch = {
  id: number
  version: number
  batch_number: string
  expiry: string
  quantity: string
  purchase_rate: string
  mrp: string
  expired: boolean
  near_expiry: boolean
}
export type StockItem = {
  medicine_id: number
  item_code: string | null
  name: string
  kind: 'medicine' | 'consumable' | 'retail'
  category: string | null
  shelf: string | null
  gst_pct: string | null
  reorder_level: string | null
  available: string
  expired: string
  status: 'ok' | 'low' | 'out'
  batches: Batch[]
}
export type StockPage = { items: StockItem[]; total: number; page: number; page_size: number }
export type Movement = { id: number; kind: string; quantity: string; quantity_after: string; moved_at: string; created_by: string | null }
export type BatchDetail = {
  batch: Batch & { item_name: string; item_code: string | null; item_kind: string }
  items: Movement[]
  total: number
  page: number
  page_size: number
}
export type ListedBatch = {
  batch_id: number
  item_code: string | null
  item_name: string
  kind: string
  batch_number: string
  expiry: string
  quantity: string
  value: string
}
export type ExpiryList = { days: number; items: (ListedBatch & { status: 'expired' | 'near_expiry'; days_left: number })[] }
export type ReorderList = {
  items: { medicine_id: number; item_code: string | null; name: string; kind: string; reorder_level: string; available: string }[]
  without_level: number
}
export type DeadList = { days: number; items: (ListedBatch & { last_outward: string | null; since: string | null })[]; value_total: string }
export type AdjustmentRow = {
  id: number
  created_at: string
  created_by: string | null
  batch_number: string
  item_name: string
  direction: 'in' | 'out'
  quantity: string
  quantity_after: string
  reason: string
  note: string | null
}
export type AdjustmentList = { items: AdjustmentRow[]; total: number; page: number; page_size: number }

export type SupplierRow = { id: number; name: string; is_active: boolean; credit_days: number | null; balance: string; overdue: string; credit_on_account: string }
export type SupplierList = { items: SupplierRow[]; total: number; page: number; page_size: number }
export type LedgerEntry = {
  id: number
  entry_date: string
  entry_type: string
  debit: string
  credit: string
  running_balance: string
  reference: string | null
}
export type OpenInvoice = {
  id: number
  entry_number: string
  invoice_number: string
  invoice_date: string
  due_date: string | null
  grand_total: string
  outstanding: string
  status: InvoiceStatus
}
export type Ledger = {
  supplier: { id: number; name: string; is_active: boolean; credit_days: number | null }
  opening_balance: string
  balance: string
  credit_on_account: string
  overdue: string
  items: LedgerEntry[]
  total: number
  page: number
  page_size: number
  open_invoices: OpenInvoice[]
}
export type Payment = {
  id: number
  version: number
  payment_number: string
  supplier_id: number
  paid_on: string
  payment_mode_name: string | null
  reference: string | null
  amount: string
  allocated: string
  unapplied: string
  status: 'saved' | 'cancelled'
  cancelled_reason: string | null
  allocations: { id: number; invoice_id: number; entry_number: string; invoice_number: string; amount: string; is_active: boolean }[]
}
export type PaymentList = { items: Payment[]; total: number; page: number; page_size: number }
export type ReturnList = { items: ReturnRow[]; total: number; page: number; page_size: number }

export const STATUS_LABEL: Record<string, string> = {
  due: 'Due',
  overdue: 'Overdue',
  part_paid: 'Part paid',
  paid: 'Paid',
  cancelled: 'Cancelled',
  saved: 'Saved',
}
export const STATUS_TONE: Record<string, Tone> = { due: 'amber', overdue: 'rose', part_paid: 'blue', paid: 'green', cancelled: 'grey', saved: 'teal' }
export const MOVEMENT_LABEL: Record<string, string> = {
  purchase: 'Purchase',
  purchase_cancel: 'Purchase cancelled',
  purchase_return: 'Return to supplier',
  adjustment: 'Adjustment',
  sale: 'Sale',
  sale_return: 'Sale return',
  opening: 'Opening stock',
}

export const keys = {
  all: ['pharmacy'] as const,
  options: (branchId: number | undefined) => ['pharmacy', 'options', branchId] as const,
  purchases: (branchId: number | undefined, query: string) => ['pharmacy', 'purchases', branchId, query] as const,
  purchase: (id: number) => ['pharmacy', 'purchase', id] as const,
  previous: (branchId: number | undefined, medicineId: number | null) => ['pharmacy', 'previous', branchId, medicineId] as const,
  stock: (branchId: number | undefined, query: string) => ['pharmacy', 'stock', branchId, query] as const,
  batch: (id: number, page: number) => ['pharmacy', 'batch', id, page] as const,
  list: (name: string, branchId: number | undefined, query: string) => ['pharmacy', name, branchId, query] as const,
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : String(err))

/** "43.000" as "43", "2.500" as "2.5": quantities in the item's sale unit, shown without trailing zeros. */
export function formatQuantity(value: string): string {
  return /^-?\d+\.\d+$/.test(value) ? value.replace(/\.?0+$/, '') : value
}
/** Whether a decimal string is zero ("0.000"). */
export const isZero = (value: string): boolean => /^-?0+(\.0*)?$/.test(value.trim())

/** The sum of quantities (up to three decimals) as an exact decimal string, without floating point. */
export function addQuantities(values: string[]): string {
  let thousandths = 0n
  for (const v of values) {
    const m = /^(\d+)(?:\.(\d{0,3}))?$/.exec(v.trim())
    if (m) thousandths += BigInt(m[1]!) * 1000n + BigInt((m[2] ?? '').padEnd(3, '0') || '0')
  }
  return formatQuantity(`${thousandths / 1000n}.${String(thousandths % 1000n).padStart(3, '0')}`)
}

/** A signed movement: "+40" or "-1". */
export const signedQuantity = (value: string): string => (value.startsWith('-') ? formatQuantity(value) : `+${formatQuantity(value)}`)

export const query = (params: Record<string, string | number | boolean | null | undefined>): string => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '' && v !== false) p.set(k, String(v))
  const text = p.toString()
  return text ? `?${text}` : ''
}

export function usePharmacyOptions() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<Options>('/pharmacy/options'), staleTime: 30_000 })
}

export function useInvoices(params: { status: string; supplier_id: string; q: string; page: number }) {
  const { branch } = useAuth()
  const text = query({ status: params.status === 'all' ? null : params.status, supplier_id: params.supplier_id, q: params.q, page: params.page })
  return useQuery({
    queryKey: keys.purchases(branch?.id, text),
    queryFn: () => api<InvoiceList>(`/pharmacy/purchases${text}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
}

export function useInvoice(id: number | null) {
  return useQuery({
    queryKey: keys.purchase(id ?? 0),
    queryFn: () => api<InvoiceDetail>(`/pharmacy/purchases/${id}`),
    enabled: id !== null,
    staleTime: 0,
  })
}

export function usePreviousPurchase(medicineId: number | null, enabled: boolean) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.previous(branch?.id, medicineId),
    queryFn: () => api<Previous>(`/pharmacy/purchases/previous?medicine_id=${medicineId}`),
    enabled: enabled && medicineId !== null,
  })
}

export function useStock(params: { q: string; kind: string; page: number }) {
  const { branch } = useAuth()
  const text = query({ q: params.q, kind: params.kind === 'all' ? null : params.kind, page: params.page })
  return useQuery({
    queryKey: keys.stock(branch?.id, text),
    queryFn: () => api<StockPage>(`/pharmacy/stock${text}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
}

export function useBatchDetail(id: number | null, page = 1) {
  return useQuery({
    queryKey: keys.batch(id ?? 0, page),
    queryFn: () => api<BatchDetail>(`/pharmacy/stock/batches/${id}${query({ page })}`),
    enabled: id !== null,
    staleTime: 0,
  })
}

/** One of the read-only lists of the stock tabs and the supplier page. */
export function useList<T>(name: string, path: string) {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.list(name, branch?.id, path), queryFn: () => api<T>(path), placeholderData: keepPreviousData, staleTime: 0 })
}

/** True for text that is a plain decimal number (an amount or a quantity typed on the keyboard). */
export const isDecimal = (text: string): boolean => /^\d+(\.\d+)?$/.test(text.trim())

/** The open invoices of a supplier, oldest first, as the grid a payment is applied across. */
export const oldestFirst = (invoices: OpenInvoice[]): OpenInvoice[] =>
  [...invoices].sort((a, b) => (a.invoice_date === b.invoice_date ? a.id - b.id : a.invoice_date < b.invoice_date ? -1 : 1))

/** What the typed allocations add up to, in paise (an empty or invalid field counts as nothing). */
export const allocatedPaise = (values: Record<number, string>): bigint => Object.values(values).reduce((sum, v) => sum + (toPaise(v) ?? 0n), 0n)

/** "Applied ₹500.00 of ₹500.00. ₹0.00 stays on account." as one line. */
export function leftText(amount: string, values: Record<number, string>): string {
  const total = toPaise(amount) ?? 0n
  const applied = allocatedPaise(values)
  return `Applied ${formatMoney(fromPaise(applied))} of ${formatMoney(fromPaise(total))}. ${formatMoney(fromPaise(total > applied ? total - applied : 0n))} stays on account.`
}
