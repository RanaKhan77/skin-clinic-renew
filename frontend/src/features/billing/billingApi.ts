// Shapes and reads of the billing API (backend/app/modules/billing; F-11-T7). Every amount is a decimal string the
// server worked out; the screens show it and, for a request, send text back (inv#10).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import type { Tone } from '../../components/ui/Misc'

export type Named = { id: number; name: string }
export type PatientLink = { id: number; patient_number: string; full_name: string }

export type BillingOptions = {
  branch_id: number
  today: string
  bill_categories: (Named & { code: string })[]
  payment_modes: (Named & { needs_reference: boolean; system_code: string | null })[]
  corporate_discounts: (Named & { percent: string })[]
  payment_heads: Named[]
  expense_heads: Named[]
  procedures: (Named & { code: string | null; clinical_type: string | null })[]
  cess_rates: (Named & { percent: string })[]
  discount_limit: string
  payment_head_required: boolean
  opening_cash_entry: boolean
  journeys_enabled: boolean
  can: Record<string, boolean>
}

export type BillStatus = 'unpaid' | 'part_paid' | 'paid' | 'cancelled'
export const STATUS_TEXT: Record<string, string> = { unpaid: 'Unpaid', part_paid: 'Part paid', paid: 'Paid', cancelled: 'Cancelled' }
export const STATUS_TONE: Record<string, Tone> = { unpaid: 'rose', part_paid: 'amber', paid: 'green', cancelled: 'grey' }

export type VisitBill = { id: number; bill_number: string; kind: string; status: string; total: string; balance: string }
export type VisitRow = {
  id: number
  visit_number: string
  visited_at: string
  patient: PatientLink
  doctor: Named
  registration_fee_due: string
  consultation_fee_due: string
  registration_fee_note: string | null
  consultation_fee_note: string | null
  to_bill: boolean
  bills: VisitBill[]
}
export type VisitsPage = { date: string; items: VisitRow[]; total: number; page: number; page_size: number }

export type BillRow = {
  id: number
  bill_number: string
  bill_date: string
  branch_id: number
  kind: string
  category?: string
  patient: PatientLink
  visit_number?: string | null
  doctor: string | null
  total: string
  received: string
  balance: string
  status: string
  version: number
}
export type BillList = { items: BillRow[]; total: number; page: number; page_size: number }
export type OutstandingList = BillList & { on_account: { patient_id: number; amount: string }[] }

export type BillLine = {
  line_no: number
  item_kind: string
  procedure_master_id: number | null
  item_name: string
  hsn_sac: string | null
  clinical_type: string | null
  cgst_pct: string
  sgst_pct: string
  entry_mode: string
  rate: string | null
  quantity: string
  discount_pct: string | null
  corporate_discount_id: number | null
  corporate_discount_name: string | null
  gross: string
  discount: string
  taxable: string
  cgst: string
  sgst: string
  igst: string
  cess: string
  amount: string
  comment: string | null
  journey_id: number | null
}

export type BillTotals = {
  gross: string
  discount: string
  taxable: string
  cgst: string
  sgst: string
  igst: string
  cess: string
  net: string
  round_off: string
  total: string
}

export type BillDetail = BillTotals & {
  id: number
  bill_number: string
  bill_date: string
  billed_at: string
  kind: string
  origin: string
  category: Named | null
  patient: PatientLink | null
  visit: { id: number; visit_number: string; visited_at: string } | null
  doctor: Named | null
  payment_head: Named | null
  total_in_words: string
  received: string
  balance: string
  status: string
  billed_by: string | null
  settled_by: string | null
  settled_at: string | null
  edit_count: number
  edited_by: string | null
  edited_at: string | null
  cancel_reason: string | null
  cancelled_by: string | null
  cancelled_at: string | null
  version: number
  lines: BillLine[]
  allocations: { id: number; payment_id: number; receipt_number: string; paid_at: string; allocated_on: string; amount: string; modes: { name: string; amount: string }[] }[]
  refunds: { id: number; refund_number: string; refunded_at: string; amount: string; mode: string; reason: string; approved_by: string | null }[]
  versions: { number: number; reason: string; edited_at: string; edited_by: string | null }[]
  can: { print: boolean; edit: boolean; cancel: boolean; collect: boolean; refund: boolean }
}

export type Preview = BillTotals & { bill_date: string; total_in_words: string; lines: BillLine[] }

export type PaymentRow = {
  id: number
  receipt_number: string
  branch_id: number
  paid_at: string
  paid_on: string
  patient: PatientLink | null
  amount: string
  allocated: string
  on_account: string
  modes: string[]
  version: number
}
export type PaymentsPage = { items: PaymentRow[]; total: number; page: number; page_size: number }
export type PaymentReceipt = {
  id: number
  receipt_number: string
  patient_id: number
  paid_on: string
  amount: string
  allocated: string
  on_account: string
  version: number
}

export type History = {
  patient: PatientLink
  bills: { id: number; bill_number: string; bill_date: string; kind: string; status: string; total: string; received: string; balance: string }[]
  payments: PaymentRow[]
  refunds: { id: number; refund_number: string; refunded_on: string; bill_id: number; bill_number: string; amount: string; mode: string }[]
  outstanding: string
  on_account: string
}

export type ModePart = { payment_mode_id: number; mode: string; is_cash: boolean; amount: string }
export type CloseRow = {
  id: number
  date: string
  status: string
  opening_cash: string
  opening_source: string
  collected: string
  refunded: string
  expenses: string
  expected_cash: string
  counted_cash: string
  difference: string
  version: number
  difference_reason: string | null
  closed_by: string | null
  closed_at: string | null
  reopen_reason: string | null
  reopened_by: string | null
  reopened_at: string | null
}
export type ExpenseRow = {
  id: number
  expense_head_id: number
  payment_mode_id: number
  amount: string
  version: number
  expense_head: string
  mode: string
  note: string | null
}
export type DayTransaction = {
  kind: string
  id: number
  at: string
  number: string | null
  bill_number: string | null
  patient: PatientLink | null
  expense_head: string | null
  modes: string[]
  amount: string
}
export type DayView = {
  date: string
  today: string
  status: string
  opening_cash_entry: boolean
  opening_cash: string
  opening_source: string
  carried_from: string | null
  collected: string
  refunded: string
  expenses: string
  by_mode: { collections: ModePart[]; refunds: ModePart[]; expenses: ModePart[]; expenses_by_head: { expense_head_id: number; head: string; amount: string }[] }
  expected_cash: string
  expense_rows: ExpenseRow[]
  transactions: DayTransaction[]
  close: CloseRow | null
  history: CloseRow[]
  can: { add_expense: boolean; edit_expenses: boolean; close: boolean; reopen: boolean }
}

export const keys = {
  all: ['billing'] as const,
  options: (branchId: number | undefined) => ['billing', 'options', branchId] as const,
  visits: (branchId: number | undefined, date: string | null, page: number) => ['billing', 'visits', branchId, date, page] as const,
  bills: (branchId: number | undefined, query: string) => ['billing', 'bills', branchId, query] as const,
  bill: (id: number) => ['billing', 'bill', id] as const,
  outstanding: (branchId: number | undefined, query: string) => ['billing', 'outstanding', branchId, query] as const,
  payments: (branchId: number | undefined, query: string) => ['billing', 'payments', branchId, query] as const,
  payment: (id: number) => ['billing', 'payment', id] as const,
  history: (patientId: number) => ['billing', 'history', patientId] as const,
  day: (branchId: number | undefined, date: string | null) => ['billing', 'day', branchId, date] as const,
}

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : 'Something went wrong. Try again.')

const qs = (params: Record<string, string | number | null | undefined>) => {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') q.set(k, String(v))
  const text = q.toString()
  return text ? `?${text}` : ''
}

export function useBillingOptions() {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.options(branch?.id), queryFn: () => api<BillingOptions>('/billing/options'), staleTime: 30_000 })
}

export function useVisitsToBill(date: string | null, page: number) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: keys.visits(branch?.id, date, page),
    queryFn: () => api<VisitsPage>(`/billing/visits${qs({ date, page })}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
}

export function useBills(tab: 'today' | 'all', page: number, enabled = true) {
  const { branch } = useAuth()
  const query = qs({ tab, page })
  return useQuery({ queryKey: keys.bills(branch?.id, query), queryFn: () => api<BillList>(`/billing/bills${query}`), placeholderData: keepPreviousData, staleTime: 0, enabled })
}

export type OutstandingFilter = { patient_id?: number | null; doctor_id?: number | null; from?: string; to?: string; page?: number }
export function useOutstanding(filter: OutstandingFilter, enabled = true) {
  const { branch } = useAuth()
  const query = qs({ ...filter })
  return useQuery({
    queryKey: keys.outstanding(branch?.id, query),
    queryFn: () => api<OutstandingList>(`/billing/outstanding${query}`),
    placeholderData: keepPreviousData,
    staleTime: 0,
    enabled,
  })
}

/** Every outstanding bill of one patient, read page by page (a bounded loop), as one list; the on-account money is the
 *  first page's. A payment is shared out over all of them, so no page may be missing. */
export function useAllOutstanding(patientId: number | null, enabled = true) {
  const { branch } = useAuth()
  return useQuery({
    queryKey: [...keys.outstanding(branch?.id, qs({ patient_id: patientId })), 'all'] as const,
    queryFn: async (): Promise<OutstandingList> => {
      let first: OutstandingList | null = null
      const items: BillRow[] = []
      for (let page = 1; page <= MAX_PAGES; page++) {
        const read = await api<OutstandingList>(`/billing/outstanding${qs({ patient_id: patientId, page })}`)
        first ??= read
        items.push(...read.items)
        if (read.items.length === 0 || page * read.page_size >= read.total) break
      }
      return { ...first!, items, page: 1, page_size: items.length }
    },
    staleTime: 0,
    enabled,
  })
}
const MAX_PAGES = 50

export function useBill(id: number) {
  return useQuery({ queryKey: keys.bill(id), queryFn: () => api<BillDetail>(`/billing/bills/${id}`), staleTime: 0 })
}

export function useTodayPayments(date: string | null) {
  const { branch } = useAuth()
  const query = qs({ date })
  return useQuery({ queryKey: keys.payments(branch?.id, query), queryFn: () => api<PaymentsPage>(`/billing/payments${query}`), staleTime: 0, enabled: date !== null })
}

export function useHistory(patientId: number) {
  return useQuery({ queryKey: keys.history(patientId), queryFn: () => api<History>(`/billing/patients/${patientId}/history`), staleTime: 0 })
}

export function useDay(date: string | null, enabled = true) {
  const { branch } = useAuth()
  return useQuery({ queryKey: keys.day(branch?.id, date), queryFn: () => api<DayView>(`/billing/day-close${qs({ date })}`), staleTime: 0, enabled })
}

/** The bill kind a print is made for. */
export const printKindOf = (kind: string): 'consultation_bill' | 'procedure_bill' => (kind === 'consultation' ? 'consultation_bill' : 'procedure_bill')
