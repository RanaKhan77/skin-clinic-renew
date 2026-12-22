// Invented data for the billing screen tests (inv#8). Every amount is a decimal string, as the server sends it.
export const VISIT_ROW = {
  id: 501, visit_number: 'OP000012', visited_at: '2026-12-21T04:30:00Z',
  patient: { id: 101, patient_number: 'RA-000101', full_name: 'Test Patient One' },
  doctor: { id: 21, name: 'Dr. Test Doctor' },
  registration_fee_due: '200.00', consultation_fee_due: '500.00', registration_fee_note: null, consultation_fee_note: null,
  to_bill: true, bills: [] as unknown[],
}
export const FREE_ROW = {
  ...VISIT_ROW, id: 502, visit_number: 'OP000013', patient: { id: 102, patient_number: 'RA-000102', full_name: 'Test Patient Two' },
  registration_fee_due: '0.00', consultation_fee_due: '0.00', consultation_fee_note: 'free_revisit', to_bill: false,
}
export const VISITS = { date: '2026-12-21', items: [VISIT_ROW, FREE_ROW], total: 2, page: 1, page_size: 20 }

export const OPTIONS = {
  branch_id: 11, today: '2026-12-21',
  bill_categories: [{ id: 1, name: 'Consultation', code: 'consultation' }, { id: 2, name: 'Procedure', code: 'procedure' }],
  payment_modes: [
    { id: 1, name: 'Cash', needs_reference: false, system_code: 'cash' },
    { id: 2, name: 'Card', needs_reference: true, system_code: null },
    { id: 3, name: 'UPI', needs_reference: true, system_code: null },
  ],
  corporate_discounts: [{ id: 5, name: 'Test Corporate', percent: '10' }],
  payment_heads: [{ id: 31, name: 'Test Dermatology' }],
  expense_heads: [{ id: 41, name: 'Test Courier' }],
  procedures: [{ id: 61, name: 'Test Acne Peel', code: 'TAP', clinical_type: 'Medical' }, { id: 62, name: 'Test Hair PRP', code: 'THP', clinical_type: 'Medical' }],
  cess_rates: [], discount_limit: '10', payment_head_required: false, opening_cash_entry: false, journeys_enabled: true,
  can: {},
}

export const LINE = {
  line_no: 1, item_kind: 'procedure', procedure_master_id: 61, doctor_id: null, item_name: 'Test Acne Peel', hsn_sac: '999311',
  clinical_type: 'Medical', tax_rate_id: 3, cgst_pct: '9', sgst_pct: '9', igst_pct: '0', cess_pct: '0', entry_mode: 'exclusive',
  rate: '2000.00', quantity: '1', discount_pct: null, corporate_discount_id: null, corporate_discount_name: null,
  gross: '2000.00', discount: '0.00', taxable: '2000.00', cgst: '180.00', sgst: '180.00', igst: '0.00', cess: '0.00', amount: '2360.00',
  comment: null, journey_id: 301,
}
export const BILL = {
  id: 701, bill_number: 'TB1/PB/26-27/0001', bill_date: '2026-12-21', billed_at: '2026-12-21T05:00:00Z', branch_id: 11, kind: 'procedure',
  origin: 'clinic', category: { id: 2, name: 'Procedure' }, patient: { id: 101, patient_number: 'RA-000101', full_name: 'Test Patient One' },
  visit: { id: 501, visit_number: 'OP000012', visited_at: '2026-12-21T04:30:00Z' }, doctor: { id: 21, name: 'Dr. Test Doctor' },
  department: null, payment_head: { id: 31, name: 'Test Dermatology' },
  gross: '2000.00', discount: '0.00', taxable: '2000.00', cgst: '180.00', sgst: '180.00', igst: '0.00', cess: '0.00', net: '2360.00',
  round_off: '0.00', total: '2360.00', total_in_words: 'Rupees Two Thousand Three Hundred Sixty Only', received: '0.00', balance: '2360.00',
  status: 'unpaid', billed_by: 'Test Reception', settled_by: null, settled_at: null, edit_count: 0, edited_by: null, edited_at: null,
  cancel_reason: null, cancelled_by: null, cancelled_at: null, version: 1, lines: [LINE], allocations: [], refunds: [], versions: [],
  can: { print: true, edit: true, cancel: true, collect: true, refund: false },
}
export const CONSULT_BILL = {
  ...BILL, id: 702, bill_number: 'TB1/CB/26-27/0001', kind: 'consultation', category: { id: 1, name: 'Consultation' },
  lines: [
    { ...LINE, item_kind: 'registration', item_name: 'Registration fee', procedure_master_id: null, rate: '200.00', gross: '200.00', taxable: '200.00', cgst: '0.00', sgst: '0.00', amount: '200.00', cgst_pct: '0', sgst_pct: '0', line_no: 1, journey_id: null },
    { ...LINE, item_kind: 'consultation', item_name: 'Consultation charge', procedure_master_id: null, rate: '500.00', gross: '500.00', taxable: '500.00', cgst: '0.00', sgst: '0.00', amount: '500.00', cgst_pct: '0', sgst_pct: '0', line_no: 2, journey_id: null },
  ],
  gross: '700.00', taxable: '700.00', cgst: '0.00', sgst: '0.00', net: '700.00', total: '700.00', balance: '700.00', total_in_words: 'Rupees Seven Hundred Only',
}
export const LIST_ITEM = {
  id: 701, bill_number: 'TB1/PB/26-27/0001', bill_date: '2026-12-21', branch_id: 11, kind: 'procedure', category: 'Procedure',
  patient: { id: 101, patient_number: 'RA-000101', full_name: 'Test Patient One' }, visit_id: 501, visit_number: 'OP000012',
  doctor: 'Dr. Test Doctor', total: '2360.00', received: '0.00', balance: '2360.00', status: 'unpaid', version: 1,
}
export const OUTSTANDING = {
  items: [
    { id: 701, bill_number: 'TB1/PB/26-27/0001', bill_date: '2026-12-18', branch_id: 11, kind: 'procedure', patient: LIST_ITEM.patient, doctor: 'Dr. Test Doctor', total: '2360.00', received: '1000.00', balance: '1360.00', status: 'part_paid', version: 2 },
    { id: 703, bill_number: 'TB1/CB/26-27/0002', bill_date: '2026-12-21', branch_id: 11, kind: 'consultation', patient: LIST_ITEM.patient, doctor: 'Dr. Test Doctor', total: '700.00', received: '0.00', balance: '700.00', status: 'unpaid', version: 1 },
  ],
  on_account: [{ patient_id: 101, amount: '150.00' }], total: 2, page: 1, page_size: 20,
}
export const DAY = {
  branch_id: 11, date: '2026-12-21', today: '2026-12-21', status: 'open', opening_cash_entry: false, opening_cash: '1000.00',
  opening_source: 'carried', carried_from: '2026-12-20', collected: '3000.00', refunded: '100.00', expenses: '50.00',
  by_mode: {
    collections: [{ payment_mode_id: 1, mode: 'Cash', is_cash: true, amount: '2000.00' }, { payment_mode_id: 2, mode: 'Card', is_cash: false, amount: '1000.00' }],
    refunds: [{ payment_mode_id: 1, mode: 'Cash', is_cash: true, amount: '100.00' }],
    expenses: [{ payment_mode_id: 1, mode: 'Cash', is_cash: true, amount: '50.00' }],
    expenses_by_head: [{ expense_head_id: 41, head: 'Test Courier', amount: '50.00' }],
  },
  expected_cash: '2850.00',
  expense_rows: [{ id: 91, spent_on: '2026-12-21', expense_head_id: 41, payment_mode_id: 1, amount: '50.00', is_active: true, version: 1, expense_head: 'Test Courier', mode: 'Cash', note: 'Sample parcel' }],
  transactions: [
    { kind: 'payment', id: 801, at: '2026-12-21T05:30:00Z', number: 'TB1/RC/26-27/0001', bill_number: null, patient: LIST_ITEM.patient, expense_head: null, modes: ['Cash'], amount: '2000.00' },
    { kind: 'refund', id: 811, at: '2026-12-21T06:30:00Z', number: 'TB1/RC/26-27/0002', bill_number: 'TB1/PB/26-27/0001', patient: LIST_ITEM.patient, expense_head: null, modes: ['Cash'], amount: '100.00' },
  ],
  close: null, history: [], can: { add_expense: true, edit_expenses: true, close: true, reopen: false },
}
export const CLOSE = {
  id: 951, date: '2026-12-21', status: 'closed', opening_cash: '1000.00', opening_source: 'carried', collected: '3000.00', refunded: '100.00',
  expenses: '50.00', expected_cash: '2850.00', counted_cash: '2850.00', difference: '0.00', version: 1, by_mode: DAY.by_mode,
  difference_reason: null, closed_by: 'Test Reception', closed_at: '2026-12-21T12:00:00Z', reopen_reason: null, reopened_by: null, reopened_at: null,
}
export const HISTORY = {
  patient: LIST_ITEM.patient,
  bills: [{ id: 701, bill_number: 'TB1/PB/26-27/0001', bill_date: '2026-12-18', branch_id: 11, kind: 'procedure', status: 'part_paid', total: '2360.00', received: '1000.00', balance: '1360.00' }],
  payments: [{ id: 801, receipt_number: 'TB1/RC/26-27/0001', branch_id: 11, paid_at: '2026-12-18T05:30:00Z', paid_on: '2026-12-18', patient: LIST_ITEM.patient, amount: '1150.00', allocated: '1000.00', on_account: '150.00', modes: ['Cash'], version: 1 }],
  refunds: [{ id: 811, refund_number: 'TB1/RC/26-27/0002', refunded_on: '2026-12-19', bill_id: 701, bill_number: 'TB1/PB/26-27/0001', amount: '100.00', mode: 'Cash' }],
  outstanding: '1360.00', on_account: '150.00',
}
