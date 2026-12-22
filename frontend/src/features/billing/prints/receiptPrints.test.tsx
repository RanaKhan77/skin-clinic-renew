import { render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch, json, ME, on, token, type Route as FakeRoute } from '../../../test/fakeApi'
import { renderApp } from '../../../test/renderApp'
import { ReceiptPrint } from './ReceiptPrint'
import { RefundNotePrint } from './RefundNotePrint'
import { PaymentFacts } from './shared'
import type { PaymentBlock, ReceiptPrint as ReceiptData, RefundNotePrint as RefundData } from './printsApi'

// F-11-T4 (Master PRD F-11-T06 part; PRD #95 req. 16, 18; §10.1.5, §10.1.7): the payment receipt and the refund
// note show their blocks and fields in print order, A4 or A5, with the DUPLICATE mark, from the server's stored
// values; nothing is added up in the browser. Invented data only.

const common = {
  copy_number: 1,
  duplicate: false,
  header: { name: 'Test Clinic Trivandrum', header_lines: ['Skin and hair care'], address: '1 Test Road', phone: '0000 000000', email: null, gstin: '00TESTGSTIN00Z0', drug_licence_numbers: null, logo_url: null, logo_expires_in: null },
  clinic_type: null,
  paper_size: 'A4',
  patient: { id: 3, patient_number: 'TP-0003', title: 'Ms', full_name: 'Test Patient Three', age: 34, gender: 'Female', mobile: '+910000000003', address: '9 Test Lane' },
  marks: { duplicate: false, cancelled: null, edited_on: null },
  footer: { declaration: 'Test declaration text.', terms: null, computer_generated: 'This is a computer-generated document.' },
}

const receipt: ReceiptData = {
  ...common,
  kind: 'receipt',
  title: 'PAYMENT RECEIPT',
  document_id: 5,
  receipt: { receipt_number: 'TB1/RC/2026-27/00005', date: '2026-12-21', time: '10:15' },
  received_with_thanks: 'Received with thanks the sum of Rupees Three Thousand Only',
  total_in_words: 'Rupees Three Thousand Only',
  description: 'Bills settled: TB1/procedure/2026-27/00001, TB1/procedure/2026-27/00002',
  amount: '3000.00',
  modes: [
    { mode: 'Cash', amount: '2000.00', reference: null },
    { mode: 'Test Card', amount: '1000.00', reference: '4321' },
  ],
  bills: [
    { allocation_id: 11, bill_number: 'TB1/procedure/2026-27/00001', bill_date: '2026-12-18', allocated_on: '2026-12-21', applied: '1770.00', balance_after: '0.00' },
    { allocation_id: 12, bill_number: 'TB1/procedure/2026-27/00002', bill_date: '2026-12-21', allocated_on: '2026-12-21', applied: '1000.00', balance_after: '230.50' },
  ],
  balance_after: '230.50',
  on_account: '0.00',
  received_by: { name: 'Test Desk', date: '2026-12-21', time: '10:15' },
}

const note: RefundData = {
  ...common,
  kind: 'refund_note',
  title: 'REFUND NOTE',
  document_id: 6,
  refund: { refund_number: 'TB1/RC/2026-27/00006', date: '2026-12-21', time: '11:40' },
  bill: { bill_number: 'TB1/procedure/2026-27/00001', bill_date: '2026-12-18', total: '1770.00' },
  amount: '300.00',
  total_in_words: 'Rupees Three Hundred Only',
  reason: 'Test session not given',
  mode: 'Test Card',
  reference: '4321',
  approved_by: { name: 'Test Manager', date: '2026-12-21', time: '11:40' },
}

/** The labels appear in the sheet's text in this order. */
function inOrder(sheet: HTMLElement, labels: string[]) {
  const text = sheet.textContent ?? ''
  let at = -1
  for (const label of labels) {
    const found = text.indexOf(label, at + 1)
    expect(found, `"${label}" after position ${at}`).toBeGreaterThan(at)
    at = found
  }
}

describe('Payment receipt print (§10.1.5)', () => {
  it('shows the receipt, the payer, the payment and the bills settled in print order', () => {
    render(<ReceiptPrint data={receipt} />)
    const sheet = screen.getByRole('article', { name: 'Payment receipt' })
    expect(sheet).toHaveAttribute('data-paper', 'A4')
    inOrder(sheet, [
      'Test Clinic Trivandrum', 'PAYMENT RECEIPT',
      'Receipt', 'Receipt number', 'TB1/RC/2026-27/00005', 'Date', 'Received with thanks the sum of Rupees Three Thousand Only',
      'To', 'Name', 'Ms Test Patient Three', 'Address', '9 Test Lane', 'Contact number', '+910000000003',
      'Payment', 'Description', 'Bills settled: TB1/procedure/2026-27/00001', 'Payment mode', 'Cash', '₹\u00a02,000.00', 'Test Card', 'Reference 4321', '₹\u00a01,000.00',
      'Amount', '₹\u00a03,000.00',
      'Bills settled', 'TB1/procedure/2026-27/00001', '₹\u00a01,770.00', '₹\u00a00.00', 'TB1/procedure/2026-27/00002', '₹\u00a01,000.00', '₹\u00a0230.50',
      'Balance after this payment', '₹\u00a0230.50', 'On account', '₹\u00a00.00',
      'Test declaration text.', 'Received by', 'Test Desk', 'This is a computer-generated document.',
    ])
    expect(within(sheet).queryByRole('note', { name: 'DUPLICATE' })).not.toBeInTheDocument()
  })

  it('says when the money stays on account, prints A5 and stamps a duplicate', () => {
    render(<ReceiptPrint data={{ ...receipt, paper_size: 'A5', bills: [], description: 'On account', balance_after: '0.00', on_account: '3000.00', copy_number: 2, duplicate: true, marks: { duplicate: true, cancelled: null, edited_on: null } }} />)
    const sheet = screen.getByRole('article', { name: 'Payment receipt' })
    expect(sheet).toHaveAttribute('data-paper', 'A5')
    expect(within(sheet).getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
    inOrder(sheet, ['Bills settled', 'No bill was settled by this payment.', 'Balance after this payment', '₹\u00a00.00', 'On account', '₹\u00a03,000.00'])
  })
})

describe('Refund note print (§10.1.7)', () => {
  it('shows the refund, the original bill, the amount in figures and words, the reason, mode and approver in order', () => {
    render(<RefundNotePrint data={note} />)
    const sheet = screen.getByRole('article', { name: 'Refund note' })
    expect(sheet).toHaveAttribute('data-paper', 'A4')
    inOrder(sheet, [
      'Test Clinic Trivandrum', 'REFUND NOTE',
      'Refund', 'Refund number', 'TB1/RC/2026-27/00006', 'Date',
      'To', 'Name', 'Ms Test Patient Three', 'Address', 'Contact number',
      'Original bill', 'Bill number', 'TB1/procedure/2026-27/00001', 'Bill date', 'Bill total', '₹\u00a01,770.00',
      'Refund', 'Amount', '₹\u00a0300.00', 'Rupees Three Hundred Only', 'Reason', 'Test session not given', 'Mode', 'Test Card', 'Reference 4321',
      'Approved by', 'Test Manager', 'This is a computer-generated document.',
    ])
  })

  it('prints A5 and stamps a duplicate', () => {
    render(<RefundNotePrint data={{ ...note, paper_size: 'A5', reference: null, copy_number: 3, duplicate: true, marks: { duplicate: true, cancelled: null, edited_on: null } }} />)
    const sheet = screen.getByRole('article', { name: 'Refund note' })
    expect(sheet).toHaveAttribute('data-paper', 'A5')
    expect(within(sheet).getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
    expect(within(sheet).queryByText(/Reference/)).not.toBeInTheDocument()
  })
})

describe('The payment rows on a bill print (review F1 of F-11-T3)', () => {
  afterEach(() => vi.restoreAllMocks())

  it('keys each payment row by its allocation, so a payment applied twice to one bill shows two rows', () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
    const pay: PaymentBlock = {
      status: 'part_paid', received: '1000.00', balance_due: '770.00', refunds: [],
      payments: [
        { allocation_id: 1, receipt_number: 'TB1/RC/2026-27/00001', date: '2026-12-21', applied: '400.00', whole: false, payment_amount: '1000.00', modes: [{ mode: 'Cash', amount: '1000.00' }] },
        { allocation_id: 2, receipt_number: 'TB1/RC/2026-27/00001', date: '2026-12-21', applied: '600.00', whole: false, payment_amount: '1000.00', modes: [{ mode: 'Cash', amount: '1000.00' }] },
      ],
    }
    render(<PaymentFacts pay={pay} />)
    expect(screen.getByText('Cash ₹ 400.00')).toBeInTheDocument()
    expect(screen.getByText('Cash ₹ 600.00')).toBeInTheDocument()
    expect(errors.mock.calls.some((call) => String(call[0]).includes('same key'))).toBe(false)
  })
})

const signedIn = (permissions: string[]): FakeRoute => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))

describe('The print page opens the receipt and the refund note', () => {
  beforeEach(() => {
    vi.spyOn(window, 'print').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('a receipt opened by its address records a copy and shows the receipt', async () => {
    fakeFetch(signedIn(['billing.print']), on('POST', '/billing/prints', () => json(200, receipt)))
    renderApp('/reception/billing/print/receipt/5')
    expect(await screen.findByRole('article', { name: 'Payment receipt' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Payment receipt' })).toBeInTheDocument()
  })

  it('a refund note opened by its address records a copy and shows the note', async () => {
    fakeFetch(signedIn(['billing.print']), on('POST', '/billing/prints', () => json(200, note)))
    renderApp('/reception/billing/print/refund_note/6')
    expect(await screen.findByRole('article', { name: 'Refund note' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Refund note' })).toBeInTheDocument()
  })
})
