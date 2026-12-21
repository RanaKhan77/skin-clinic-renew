// Invented test data for the pharmacy screens (F-14-T6). Shapes follow backend/app/modules/pharmacy reads.
import { within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'

export const P = {
  view: 'pharmacy.view',
  manage: 'pharmacy.purchases.manage',
  cancel: 'pharmacy.purchases.cancel',
  adjust: 'pharmacy.stock.adjust',
  pay: 'pharmacy.suppliers.pay',
}
export const PHARMACIST = [P.view, P.manage, P.cancel, P.adjust, P.pay]
export const MANAGER = [P.view]

export const OPTIONS = {
  branch: { id: 11, name: 'Test Branch One', kind: 'clinic', state_id: 1 },
  today: '2026-12-21',
  expiry_alert_days: 90,
  dead_stock_days: 90,
  can: { view: true, purchases_manage: true, purchases_cancel: true, stock_adjust: true, suppliers_pay: true },
  suppliers: [
    { id: 1, name: 'Test Supplies', state_id: 1, credit_days: 30 },
    { id: 2, name: 'Test Far Traders', state_id: 2, credit_days: null },
  ],
  medicines: [
    { id: 1, item_code: 'IT00001', name: 'Test Calm Cream', kind: 'medicine', gst_pct: '12.000', hsn_code: null, reorder_level: '50.000', sale_unit_id: 1, units_per_pack: null },
    { id: 2, item_code: 'IT00002', name: 'Test Exam Gloves', kind: 'consumable', gst_pct: '5.000', hsn_code: null, reorder_level: '20.000', sale_unit_id: null, units_per_pack: null },
  ],
  payment_modes: [{ id: 1, name: 'Cash' }, { id: 2, name: 'Test Card' }],
  reasons: [
    { id: 1, name: 'Test used in clinic', direction: 'out' },
    { id: 2, name: 'Test found in count', direction: 'in' },
    { id: 3, name: 'Test count correction', direction: 'both' },
  ],
  purchase_types: [],
}

export const invoiceRow = (over: Record<string, unknown> = {}) => ({
  id: 1, branch_id: 11, entry_number: 'TB1/PE/2026-27/00001', invoice_number: 'TS-0001', invoice_date: '2026-12-10', due_date: '2027-01-09',
  grand_total: '1714.00', outstanding: '642.00', status: 'part_paid', supplier_id: 1, supplier_name: 'Test Supplies', lines: 2, ...over,
})
export const INVOICES = {
  items: [
    invoiceRow(),
    invoiceRow({ id: 2, entry_number: 'TB1/PE/2026-27/00002', invoice_number: 'TS-0002', invoice_date: '2026-11-01', due_date: '2026-12-01', grand_total: '202.00', outstanding: '202.00', status: 'overdue', lines: 1 }),
    invoiceRow({ id: 3, entry_number: 'TB1/PE/2026-27/00003', invoice_number: 'TS-0003', due_date: null, supplier_id: 2, supplier_name: 'Test Far Traders', grand_total: '500.00', outstanding: '0.00', status: 'cancelled', lines: 1 }),
  ],
  total: 3, page: 1, page_size: 20,
}

export const PREVIEW = {
  supplier_id: 2, gst_mode: 'inter', due_date: null,
  totals: { gross: '200.00', discount: '10.00', taxable: '190.00', cgst: '0.00', sgst: '0.00', igst: '22.80', freight: '0.00', round_off: '0.20', grand_total: '213.00' },
  lines: [{
    line_no: 1, medicine_id: 1, item_name: 'Test Calm Cream', hsn_code: null, batch_number: 'B100', expiry: '2027-12-01', quantity: '10.000', free_quantity: '1.000',
    rate: '20.00', mrp: '30.00', discount_pct: '5.000', gst_pct: '12.000', gross: '200.00', discount_amount: '10.00', taxable: '190.00', cgst: '0.00', sgst: '0.00', igst: '22.80', amount: '212.80',
  }],
}
export const PREVIOUS = {
  previous: {
    invoice_id: 2, entry_number: 'TB1/PE/2026-27/00002', invoice_date: '2026-11-01', supplier_id: 1, supplier_name: 'Test Supplies', batch_number: 'OLD7', expiry: '2027-06-01',
    quantity: '6.000', free_quantity: '0.000', rate: '30.00', mrp: '55.00', discount_pct: '0.000', gst_pct: '12.000',
  },
}

const line = (over: Record<string, unknown>) => ({
  id: 1, line_no: 1, medicine_id: 1, medicine_batch_id: 41, item_name: 'Test Calm Cream', hsn_code: null, batch_number: 'B100', expiry: '2028-01-25', quantity: '40.000', free_quantity: '0.000',
  rate: '32.00', mrp: '55.00', discount_pct: '0.000', gst_pct: '12.000', gross: '1280.00', discount_amount: '0.00', taxable: '1280.00', cgst: '76.80', sgst: '76.80', igst: '0.00', amount: '1433.60', ...over,
})
export const RETURN_ROW = {
  id: 1, version: 1, return_number: 'TB1/PR/2026-27/00001', branch_id: 11, supplier_id: 1, supplier_name: 'Test Supplies', supplier_invoice_id: 1, entry_number: 'TB1/PE/2026-27/00001',
  invoice_number: 'TS-0001', supplier_invoice_line_id: 1, medicine_batch_id: 41, item_name: 'Test Calm Cream', batch_number: 'B100', expiry: '2028-01-25', quantity: '2.000', rate: '32.00',
  taxable: '64.00', cgst: '3.84', sgst: '3.84', igst: '0.00', round_off: '0.32', total: '72.00', applied_amount: '72.00', on_account: '0.00', reason: 'Test damaged in transit', returned_on: '2026-12-11',
}
export const INVOICE_DETAIL = {
  invoice: {
    id: 1, version: 3, entry_number: 'TB1/PE/2026-27/00001', branch_id: 11, supplier_id: 1, supplier_name: 'Test Supplies', invoice_number: 'TS-0001', invoice_date: '2026-12-10',
    delivery_number: 'DN-7', delivery_date: '2026-12-09', purchase_type_id: null, gst_mode: 'intra', due_date: '2027-01-09', status: 'saved', notes: null, cancelled_at: null, cancelled_reason: null,
    totals: { gross: '1530.00', discount: '0.00', taxable: '1530.00', cgst: '91.80', sgst: '91.80', igst: '0.00', freight: '0.00', round_off: '0.40', grand_total: '1714.00' },
    lines: [line({}), line({ id: 2, line_no: 2, medicine_id: 2, medicine_batch_id: 42, item_name: 'Test Exam Gloves', batch_number: 'G200', quantity: '100.000', rate: '2.50', mrp: '4.00', gst_pct: '5.000', gross: '250.00', taxable: '250.00', cgst: '6.25', sgst: '6.25', amount: '262.50' })],
    outstanding: '642.00', display_status: 'part_paid',
  },
  returns: [RETURN_ROW],
  allocations: [{ id: 1, payment_id: 1, payment_number: 'TB1/SP/2026-27/00001', paid_on: '2026-12-15', amount: '1000.00', is_active: true }],
}

export const batch = (over: Record<string, unknown> = {}) => ({
  id: 41, version: 4, batch_number: 'B100', expiry: '2028-01-25', quantity: '37.000', purchase_rate: '32.00', mrp: '55.00', expired: false, near_expiry: false, ...over,
})
export const STOCK = {
  branch_id: 11, today: '2026-12-21', expiry_alert_days: 90,
  items: [
    {
      medicine_id: 1, item_code: 'IT00001', name: 'Test Calm Cream', kind: 'medicine', is_active: true, category: 'Test Creams', shelf: 'A1', gst_pct: '12.000', reorder_level: '50.000',
      available: '43.000', expired: '3.000', on_hand: '46.000', status: 'low',
      batches: [batch({ id: 44, version: 2, batch_number: 'OLD9', expiry: '2026-12-11', quantity: '3.000', expired: true }), batch({ id: 43, version: 2, batch_number: 'B300', expiry: '2027-01-20', quantity: '6.000', near_expiry: true }), batch()],
    },
    {
      medicine_id: 2, item_code: 'IT00002', name: 'Test Exam Gloves', kind: 'consumable', is_active: true, category: null, shelf: null, gst_pct: '5.000', reorder_level: '20.000',
      available: '90.000', expired: '0.000', on_hand: '90.000', status: 'ok', batches: [batch({ id: 42, version: 3, batch_number: 'G200', expiry: '2027-10-17', quantity: '90.000', purchase_rate: '2.50', mrp: '4.00' })],
    },
  ],
  total: 2, page: 1, page_size: 20,
}
export const BATCH_DETAIL = {
  batch: { ...batch(), branch_id: 11, medicine_id: 1, item_code: 'IT00001', item_name: 'Test Calm Cream', item_kind: 'medicine', first_received_on: '2026-12-10' },
  items: [
    { id: 6, kind: 'adjustment', quantity: '-1.000', quantity_after: '37.000', moved_at: '2026-12-20T10:00:00+00:00', historical: false, created_by: 'Test Admin', supplier_invoice_line_id: null, purchase_return_id: null, stock_adjustment_id: 2 },
    { id: 1, kind: 'purchase', quantity: '40.000', quantity_after: '40.000', moved_at: '2026-12-10T10:00:00+00:00', historical: false, created_by: 'Test Admin', supplier_invoice_line_id: 1, purchase_return_id: null, stock_adjustment_id: null },
  ],
  total: 2, page: 1, page_size: 20,
}
export const EXPIRY = {
  today: '2026-12-21', days: 90,
  items: [
    { batch_id: 44, medicine_id: 1, item_code: 'IT00001', item_name: 'Test Calm Cream', kind: 'medicine', batch_number: 'OLD9', expiry: '2026-12-11', quantity: '3.000', value: '84.00', status: 'expired', days_left: -10 },
    { batch_id: 43, medicine_id: 1, item_code: 'IT00001', item_name: 'Test Calm Cream', kind: 'medicine', batch_number: 'B300', expiry: '2027-01-20', quantity: '6.000', value: '180.00', status: 'near_expiry', days_left: 30 },
  ],
}
export const REORDER = { today: '2026-12-21', items: [{ medicine_id: 1, item_code: 'IT00001', name: 'Test Calm Cream', kind: 'medicine', reorder_level: '50.000', available: '43.000' }], without_level: 3 }
export const DEAD = {
  today: '2026-12-21', days: 90, value_total: '250.00',
  items: [{ batch_id: 42, medicine_id: 2, item_code: 'IT00002', item_name: 'Test Exam Gloves', kind: 'consumable', batch_number: 'G200', expiry: '2027-10-17', quantity: '100.000', value: '250.00', last_outward: '2026-08-01', since: '2026-08-01' }],
}
export const ADJUSTMENTS = {
  items: [{ id: 2, created_at: '2026-12-20T10:00:00Z', created_by: 'Test Admin', batch_id: 41, batch_number: 'B100', expiry: '2028-01-25', medicine_id: 1, item_name: 'Test Calm Cream', item_kind: 'medicine', direction: 'out', quantity: '-1.000', quantity_after: '37.000', reason_id: 3, reason: 'Test count correction', note: 'Test note' }],
  total: 1, page: 1, page_size: 50,
}

export const SUPPLIERS = {
  items: [
    { id: 1, name: 'Test Supplies', is_active: true, credit_days: 30, balance: '844.00', overdue: '202.00', credit_on_account: '0.00' },
    { id: 2, name: 'Test Far Traders', is_active: true, credit_days: null, balance: '0.00', overdue: '0.00', credit_on_account: '50.00' },
  ],
  total: 2, page: 1, page_size: 20,
}
export const LEDGER = {
  supplier: { id: 1, name: 'Test Supplies', is_active: true, credit_days: 30 }, opening_balance: '0.00', balance: '844.00', credit_on_account: '0.00', overdue: '202.00',
  items: [
    { id: 1, branch_id: 11, entry_date: '2026-12-10', entry_type: 'invoice', debit: '1714.00', credit: '0.00', running_balance: '1714.00', supplier_invoice_id: 1, supplier_payment_id: null, purchase_return_id: null, reference: 'TB1/PE/2026-27/00001' },
    { id: 2, branch_id: 11, entry_date: '2026-12-11', entry_type: 'return', debit: '0.00', credit: '72.00', running_balance: '1642.00', supplier_invoice_id: 1, supplier_payment_id: null, purchase_return_id: 1, reference: 'TB1/PR/2026-27/00001' },
    { id: 3, branch_id: 11, entry_date: '2026-12-15', entry_type: 'payment', debit: '0.00', credit: '1000.00', running_balance: '642.00', supplier_invoice_id: null, supplier_payment_id: 1, purchase_return_id: null, reference: 'TB1/SP/2026-27/00001' },
  ],
  total: 3, page: 1, page_size: 20,
  open_invoices: [
    { id: 2, branch_id: 11, entry_number: 'TB1/PE/2026-27/00002', invoice_number: 'TS-0002', invoice_date: '2026-11-01', due_date: '2026-12-01', grand_total: '202.00', outstanding: '202.00', status: 'overdue' },
    { id: 1, branch_id: 11, entry_number: 'TB1/PE/2026-27/00001', invoice_number: 'TS-0001', invoice_date: '2026-12-10', due_date: '2027-01-09', grand_total: '1714.00', outstanding: '642.00', status: 'part_paid' },
  ],
}
export const PAYMENT = {
  id: 1, version: 2, payment_number: 'TB1/SP/2026-27/00001', branch_id: 11, supplier_id: 1, supplier_name: 'Test Supplies', paid_on: '2026-12-15', payment_mode_id: 1, payment_mode_name: 'Cash',
  reference: 'REF-1', amount: '1000.00', allocated: '900.00', unapplied: '100.00', status: 'saved', notes: null, cancelled_at: null, cancelled_reason: null,
  allocations: [{ id: 1, invoice_id: 1, entry_number: 'TB1/PE/2026-27/00001', invoice_number: 'TS-0001', amount: '900.00', is_active: true }],
}
export const PAYMENTS = { items: [PAYMENT], total: 1, page: 1, page_size: 20 }
export const RETURNS = { items: [RETURN_ROW], total: 1, page: 1, page_size: 20 }

export const failure = (status: number, code: string, message: string, field: string | null = null) =>
  json(status, { error: { code, message, field, request_id: 'r1' } })
export const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
export const never = (): Response => new Promise<Response>(() => {}) as unknown as Response
/** A route for a path with or without a query string. */
export const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined

/** Choose from a list the server fills: the list is on the screen before its choices are, so wait for the choice first. */
export async function choose(select: HTMLElement, name: string) {
  await within(select).findByRole('option', { name })
  await userEvent.selectOptions(select, name)
}

export { callsTo, fakeFetch, json, on, type Route }
