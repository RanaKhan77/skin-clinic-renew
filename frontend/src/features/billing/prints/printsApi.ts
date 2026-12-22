// The print data of the F-11 bill prints and the calls that record a copy (F-11-T3; PRD #95 req. 18;
// backend/app/modules/billing/prints.py). Every amount is a decimal string the server stored; the pages
// show it and add nothing up.
import { useState } from 'react'
import { useNavigate } from 'react-router'
import type { PrintPurpose } from '../../../components/ui/PrintActions'
import { api, ApiError } from '../../../lib/api'

export type PrintKind = 'consultation_bill' | 'procedure_bill' | 'consolidated_bill' | 'receipt' | 'refund_note' | 'day_close'

export type Stamp = { name: string | null; date: string | null; time: string | null } | null

export type PrintHeaderData = {
  name: string
  header_lines: string[]
  address: string | null
  phone: string | null
  email: string | null
  gstin: string | null
  drug_licence_numbers: string | null
  logo_url: string | null
  logo_expires_in: number | null
}

export type PrintMarks = {
  duplicate: boolean
  cancelled: { reason: string | null; date: string | null } | null
  edited_on: string | null
  /** Only on a day close: it was reopened, with the reason and the day. */
  reopened?: { reason: string | null; date: string | null } | null
}

export type PrintPatient = {
  id: number
  patient_number: string
  title: string | null
  full_name: string
  age: number | null
  gender: string | null
  mobile: string | null
  address: string | null
}

export type PrintLine = {
  no: number
  item_kind: string
  name: string
  hsn_sac: string | null
  clinical_type: string | null
  comment: string | null
  journey: string | null
  corporate_discount_name: string | null
  entry_mode: string
  rate: string | null
  quantity: string
  gross: string
  discount: string
  after_discount: string
  taxable: string
  cgst_pct: string
  sgst_pct: string
  igst_pct: string
  cess_pct: string
  gst_pct: string
  cgst: string
  sgst: string
  igst: string
  cess: string
  gst_amount: string
  amount: string
  bill_number?: string
}

export type PrintFooter = {
  declaration: string | null
  terms: string | null
  computer_generated: string
  prepared_by?: Stamp
  billed_by?: Stamp
  settled_by?: Stamp
}

type PrintCommon = {
  document_id: number
  copy_number: number
  duplicate: boolean
  header: PrintHeaderData
  clinic_type: string | null
  paper_size: string
  title: string
  patient: PrintPatient
  total_in_words: string
  marks: PrintMarks
  footer: PrintFooter
}

export type TaxRow = {
  cgst_pct: string
  sgst_pct: string
  cess_pct: string | null
  taxable: string
  cgst: string
  sgst: string
}

export type BillTotals = {
  total_rate: string
  total_discount: string
  non_taxable: string
  taxable: string
  cgst: string
  sgst: string
  igst: string
  total_gst: string
  cess: string | null
  net: string
  round_off: string | null
  total: string
  tax_rows: TaxRow[]
}

export type PaymentBlock = {
  status: string
  received: string
  balance_due: string
  payments: { allocation_id: number; receipt_number: string; date: string; applied: string; whole: boolean; payment_amount: string; modes: { mode: string; amount: string }[] }[]
  refunds: { refund_number: string; date: string; amount: string; mode: string }[]
}

export type BillPrint = PrintCommon & {
  kind: 'consultation_bill' | 'procedure_bill'
  visit: {
    visit_number: string | null
    date: string | null
    time: string | null
    department: string | null
    doctor: string | null
    visit_type: string | null
  }
  bill: { bill_number: string; bill_date: string; origin: string }
  lines: PrintLine[]
  totals: BillTotals
  payment: PaymentBlock
  next_appointment?: { date: string; time: string; doctor: string | null } | null
}

export type ConsolidatedPrint = PrintCommon & {
  kind: 'consolidated_bill'
  date: string
  visit: { visit_number: string }
  consultation: {
    visit_type: string | null
    department: string | null
    doctor: string | null
    registration_charge: string
    consultation_charge: string
    cgst: string
    sgst: string
    lines: PrintLine[]
  }
  procedures: { lines: PrintLine[]; total_discount: string }
  pharmacy: { lines: PrintLine[] }
  bills: { bill_number: string; kind: string; total: string }[]
  total_to_pay: string
  round_off: string | null
  received: string
  balance_due: string
}

/** The payment receipt (Master PRD §10.1.5): every bill the payment settled with the amount applied to it and the
 *  bill's balance after it, the modes with their references, and what stays on account. */
export type ReceiptPrint = PrintCommon & {
  kind: 'receipt'
  receipt: { receipt_number: string; date: string; time: string }
  received_with_thanks: string
  description: string
  amount: string
  modes: { mode: string; amount: string; reference: string | null }[]
  bills: { allocation_id: number; bill_number: string; bill_date: string; allocated_on: string; applied: string; balance_after: string }[]
  balance_after: string
  on_account: string
  received_by: Stamp
}

/** The refund note (Master PRD §10.1.7), in the receipt's layout: the original bill, the amount in figures and
 *  words, the reason, the mode and who approved it. */
export type RefundNotePrint = PrintCommon & {
  kind: 'refund_note'
  refund: { refund_number: string; date: string; time: string }
  bill: { bill_number: string; bill_date: string; total: string }
  amount: string
  reason: string
  mode: string
  reference: string | null
  approved_by: Stamp
}

/** The day close (Master PRD §10.1.7) as it was stored: the opening cash, what was collected, refunded and spent, the
 *  expected and counted cash and the difference with its reason. */
export type DayClosePrint = Omit<PrintCommon, 'patient' | 'total_in_words'> & {
  kind: 'day_close'
  day: { date: string; status: string }
  opening_cash: string
  opening_source: string
  collections: { mode: string; amount: string }[]
  collected: string
  refunds: { mode: string; amount: string }[]
  refunded: string
  expenses_by_head: { head: string; amount: string }[]
  expenses_by_mode: { mode: string; amount: string }[]
  expenses: string
  expected_cash: string
  counted_cash: string
  difference: string
  difference_reason: string | null
  closed_by: Stamp
}

export type PrintData = BillPrint | ConsolidatedPrint | ReceiptPrint | RefundNotePrint | DayClosePrint

/** A page's one opening: never cached beyond the page that shows it, so every opening records its own copy. */
export const openingKey = (kind: string, id: number) => ['billing-print', kind, id, 'opening'] as const

/** Records one copy and answers the print data (a POST, so a prefetch never records a copy). */
export const recordPrint = (kind: PrintKind, id: number, purpose: PrintPurpose) =>
  api<PrintData>('/billing/prints', { json: { kind, id, purpose } })

// The copy a screen recorded just before opening the print page, handed over for that one opening only.
const handover = new Map<string, PrintData>()
const handoverKey = (kind: string, id: number) => `${kind}:${id}`
export const hand = (kind: string, id: number, data: PrintData) => void handover.set(handoverKey(kind, id), data)
export function takeHanded(kind: string, id: number): PrintData | undefined {
  const found = handover.get(handoverKey(kind, id))
  handover.delete(handoverKey(kind, id))
  return found
}

export const printPath = (kind: string, id: number, copy: number, purpose: PrintPurpose) => `/reception/billing/print/${kind}/${id}?copy=${copy}&purpose=${purpose}`

export const errorText = (err: unknown): string => (err instanceof ApiError ? err.message : 'The print could not be made. Try again.')

/** Print or Download from a screen: records the copy, hands it to the print page and opens it. */
export function usePrintDocument(kind: PrintKind, id: number) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState<PrintPurpose | null>(null)
  const [error, setError] = useState<string | null>(null)
  const open = async (purpose: PrintPurpose) => {
    if (busy) return
    setBusy(purpose)
    setError(null)
    try {
      const data = await recordPrint(kind, id, purpose)
      hand(kind, id, data)
      void navigate(printPath(kind, id, data.copy_number, purpose))
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(null)
    }
  }
  return { open, busy, error }
}
