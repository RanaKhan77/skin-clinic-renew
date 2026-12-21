import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from '../../test/renderApp'
import {
  at, batch, BATCH_DETAIL, callsTo, choose, failure, fakeFetch, INVOICE_DETAIL, INVOICES, json, LEDGER, MANAGER, never, on, OPTIONS, PAYMENT, PAYMENTS, PHARMACIST, RETURN_ROW, RETURNS,
  signedIn, SUPPLIERS, type Route,
} from './pharmacyTestData'

// F-14-T6 (Master PRD F-14-T06; PRD #86 req. 5, 6, 13; REQ-PHA-008, REQ-PHA-009; tech spec #86 §Screens, §Testing T6): Pharmacy ›
// Suppliers: the list with balances, the supplier page (ledger, open invoices, payments, returns), recording a payment across
// invoices, allocating what is on account, cancelling a payment and returning stock to the supplier. Invented data only.

function api(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/pharmacy/options', () => json(200, OPTIONS)),
    at('GET', '/pharmacy/suppliers', () => json(200, SUPPLIERS)),
    at('GET', '/pharmacy/suppliers/1/ledger', () => json(200, LEDGER)),
    at('GET', '/pharmacy/supplier-payments', () => json(200, PAYMENTS)),
    at('GET', '/pharmacy/returns', () => json(200, RETURNS)),
    at('GET', '/pharmacy/purchases', () => json(200, { ...INVOICES, items: INVOICES.items.filter((i) => i.supplier_id === 1 && i.status !== 'cancelled') })),
    on('GET', '/pharmacy/purchases/1', () => json(200, INVOICE_DETAIL)),
    at('GET', '/pharmacy/stock/batches/41', () => json(200, BATCH_DETAIL)),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('Pharmacy › Suppliers: the list', () => {
  it('shows each supplier with its credit period, balance, overdue amount and credit on account', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/suppliers')
    const table = await screen.findByRole('table', { name: 'Suppliers' })
    const first = within(table).getByRole('row', { name: /Test Supplies/ })
    expect(within(first).getByText('30 days')).toBeInTheDocument()
    expect(within(first).getByText('₹844.00')).toBeInTheDocument()
    expect(within(first).getByText('₹202.00')).toBeInTheDocument()
    expect(within(first).getByRole('link', { name: 'Test Supplies' })).toHaveAttribute('href', '/pharmacy/suppliers/1')
    const second = within(table).getByRole('row', { name: /Test Far Traders/ })
    expect(within(second).getByText('No credit period')).toBeInTheDocument()
    expect(within(second).getByText('₹50.00')).toBeInTheDocument()
  })

  it('shows loading, empty and error states', async () => {
    api(PHARMACIST, at('GET', '/pharmacy/suppliers', () => never()))
    const view = renderApp('/pharmacy/suppliers')
    expect(await screen.findByText('Loading the suppliers…')).toBeInTheDocument()
    view.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/suppliers', () => json(200, { items: [], total: 0, page: 1, page_size: 20 })))
    const empty = renderApp('/pharmacy/suppliers')
    expect(await screen.findByText('No suppliers here')).toBeInTheDocument()
    empty.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/suppliers', () => failure(500, 'server_error', 'The suppliers failed.')))
    renderApp('/pharmacy/suppliers')
    expect(await screen.findByText('The suppliers could not be loaded')).toBeInTheDocument()
  })
})

describe('Pharmacy › Suppliers: the supplier page', () => {
  it('shows the balance, the ledger with its running balance, open invoices, payments and returns', async () => {
    api([...PHARMACIST, 'masters.view'])
    renderApp('/pharmacy/suppliers/1')
    expect(await screen.findByRole('heading', { name: 'Test Supplies' })).toBeInTheDocument()
    const summary = screen.getByRole('group', { name: 'Supplier balance' })
    expect(within(summary).getByText('₹844.00')).toBeInTheDocument()
    expect(within(summary).getByText('₹202.00')).toBeInTheDocument()
    const open = screen.getByRole('table', { name: 'Open invoices' })
    expect(within(within(open).getByRole('row', { name: /TS-0002/ })).getByText('Overdue')).toBeInTheDocument()
    const ledger = screen.getByRole('table', { name: 'Ledger' })
    const payment = within(ledger).getByRole('row', { name: /TB1\/SP\/2026-27\/00001/ })
    expect(within(payment).getByText('Payment')).toBeInTheDocument()
    expect(within(payment).getByText('₹1,000.00')).toBeInTheDocument()
    expect(within(payment).getByText('₹642.00')).toBeInTheDocument()
    expect(within(within(ledger).getByRole('row', { name: /TB1\/PR\/2026-27\/00001/ })).getByText('Return')).toBeInTheDocument()
    expect(within(await screen.findByRole('table', { name: 'Payments' })).getByText('REF-1')).toBeInTheDocument()
    expect(within(await screen.findByRole('table', { name: 'Returns to the supplier' })).getByText('Test damaged in transit')).toBeInTheDocument()
    // Supplier details are edited in Masters, not here.
    expect(screen.getByRole('link', { name: 'Edit supplier details in Masters' })).toHaveAttribute('href', '/admin/masters')
  })

  it('shows an error when the ledger cannot be loaded, and not found for an unknown supplier', async () => {
    api(PHARMACIST, at('GET', '/pharmacy/suppliers/1/ledger', () => failure(404, 'not_found', 'This supplier was not found.')))
    renderApp('/pharmacy/suppliers/1')
    expect(await screen.findByText('This supplier was not found.')).toBeInTheDocument()
  })

  it('hides the payment, return, allocate and cancel actions without their rights', async () => {
    api(MANAGER)
    renderApp('/pharmacy/suppliers/1')
    await screen.findByRole('heading', { name: 'Test Supplies' })
    expect(screen.queryByRole('button', { name: 'Record payment' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Return to supplier' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Allocate/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Cancel payment/ })).not.toBeInTheDocument()
  })
})

async function openPayment() {
  renderApp('/pharmacy/suppliers/1')
  await userEvent.click(await screen.findByRole('button', { name: 'Record payment' }))
  return screen.findByRole('dialog', { name: 'Record payment · Test Supplies' })
}

describe('Pharmacy › Suppliers: recording a payment', () => {
  it('settles the oldest invoices first, lets the user change the amounts, and sends them with one request id', async () => {
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/supplier-payments', () => json(201, { payment: PAYMENT })))
    const dialog = await openPayment()
    fireEvent.change(within(dialog).getByLabelText(/^Payment date/), { target: { value: '2026-12-21' } })
    await choose(within(dialog).getByLabelText(/^Payment mode/), 'Test Card')
    await userEvent.type(within(dialog).getByLabelText('Reference'), 'CHQ-5')
    await userEvent.type(within(dialog).getByLabelText(/^Amount paid/), '500')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Settle oldest first' }))
    expect(within(dialog).getByLabelText('Apply to TS-0002')).toHaveValue('202.00')
    expect(within(dialog).getByLabelText('Apply to TS-0001')).toHaveValue('298.00')
    expect(within(dialog).getByText(/₹0\.00 stays on account/)).toBeInTheDocument()
    // The user may change the split: 200 and 250, so 50 stays on account.
    const second = within(dialog).getByLabelText('Apply to TS-0001')
    await userEvent.clear(second)
    await userEvent.type(second, '250')
    const first = within(dialog).getByLabelText('Apply to TS-0002')
    await userEvent.clear(first)
    await userEvent.type(first, '200')
    expect(within(dialog).getByText(/₹50\.00 stays on account/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record payment' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/pharmacy/supplier-payments')).toHaveLength(1))
    const call = callsTo(fetch, 'POST', '/pharmacy/supplier-payments')[0]
    expect(call?.body).toEqual({
      supplier_id: 1, paid_on: '2026-12-21', payment_mode_id: 2, reference: 'CHQ-5', amount: '500',
      allocations: [{ invoice_id: 2, amount: '200' }, { invoice_id: 1, amount: '250' }],
    })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/Payment TB1\/SP\/2026-27\/00001 recorded/)).toBeInTheDocument()
  })

  it('refuses an amount that is not a number, and allocations above the payment, before sending', async () => {
    const fetch = api(PHARMACIST)
    const dialog = await openPayment()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record payment' }))
    expect(await within(dialog).findByText('Enter the amount paid')).toBeInTheDocument()
    expect(within(dialog).getByText('Choose the payment mode')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/^Amount paid/), '100')
    await userEvent.type(within(dialog).getByLabelText('Apply to TS-0002'), '150')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record payment' }))
    expect(await within(dialog).findByText('The amounts applied are more than the payment')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/pharmacy/supplier-payments')).toHaveLength(0)
  })

  it('shows the server\'s refusal on the invoice it names', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/supplier-payments', () => failure(422, 'allocation_exceeds_outstanding', 'More than is outstanding on this invoice.', 'allocations[0].amount')))
    const dialog = await openPayment()
    fireEvent.change(within(dialog).getByLabelText(/^Payment date/), { target: { value: '2026-12-21' } })
    await choose(within(dialog).getByLabelText(/^Payment mode/), 'Cash')
    await userEvent.type(within(dialog).getByLabelText(/^Amount paid/), '300')
    await userEvent.type(within(dialog).getByLabelText('Apply to TS-0002'), '300')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record payment' }))
    await waitFor(() => expect(within(dialog).getByLabelText('Apply to TS-0002')).toHaveAccessibleDescription('More than is outstanding on this invoice.'))
  })
})

describe('Pharmacy › Suppliers: payments already recorded', () => {
  it('applies what is on account to invoices, with the payment\'s version', async () => {
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/supplier-payments/1/allocations', () => json(200, { payment: { ...PAYMENT, unapplied: '0.00' } })))
    renderApp('/pharmacy/suppliers/1')
    const payments = await screen.findByRole('table', { name: 'Payments' })
    expect(within(payments).getByText('₹100.00')).toBeInTheDocument() // on account
    await userEvent.click(within(payments).getByRole('button', { name: 'Allocate TB1/SP/2026-27/00001' }))
    const dialog = await screen.findByRole('dialog', { name: 'Apply payment TB1/SP/2026-27/00001' })
    await userEvent.type(within(dialog).getByLabelText('Apply to TS-0002'), '100')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Apply to invoices' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/pharmacy/supplier-payments/1/allocations')).toHaveLength(1))
    const call = callsTo(fetch, 'POST', '/pharmacy/supplier-payments/1/allocations')[0]
    expect(call?.body).toEqual({ version: 2, allocations: [{ invoice_id: 2, amount: '100' }] })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
  })

  it('cancels a payment with a reason and its version', async () => {
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/supplier-payments/1/cancel', () => json(200, { payment: { ...PAYMENT, status: 'cancelled' } })))
    renderApp('/pharmacy/suppliers/1')
    const payments = await screen.findByRole('table', { name: 'Payments' })
    await userEvent.click(within(payments).getByRole('button', { name: 'Cancel payment TB1/SP/2026-27/00001' }))
    const dialog = await screen.findByRole('dialog', { name: 'Cancel payment TB1/SP/2026-27/00001' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this payment' }))
    expect(await within(dialog).findByText('Enter the reason')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Paid twice by mistake')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this payment' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/pharmacy/supplier-payments/1/cancel')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/pharmacy/supplier-payments/1/cancel')[0]?.body).toEqual({ version: 2, reason: 'Paid twice by mistake' })
  })
})

describe('Pharmacy › Suppliers: returning stock to the supplier', () => {
  it('chooses an invoice line, shows what can be returned, and sends the batch count it saw', async () => {
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/returns', () => json(201, { return: { ...RETURN_ROW, id: 2, return_number: 'TB1/PR/2026-27/00002', total: '36.00' } })))
    renderApp('/pharmacy/suppliers/1')
    await userEvent.click(await screen.findByRole('button', { name: 'Return to supplier' }))
    const dialog = await screen.findByRole('dialog', { name: 'Return to Test Supplies' })
    await choose(await within(dialog).findByLabelText(/^Invoice/), 'TS-0001 · TB1/PE/2026-27/00001')
    await choose(await within(dialog).findByLabelText(/^Line/), 'Test Calm Cream · batch B100')
    // The batch count the user sees is the one sent.
    expect(await within(dialog).findByText(/On hand: 37/)).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/^Quantity/), '1')
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Test damaged seal')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Return stock' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/pharmacy/returns')).toHaveLength(1))
    const call = callsTo(fetch, 'POST', '/pharmacy/returns')[0]
    expect(call?.body).toEqual({ invoice_line_id: 1, quantity: '1', reason: 'Test damaged seal', batch_version: batch().version })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/Return TB1\/PR\/2026-27\/00002 recorded/)).toBeInTheDocument()
  })

  it('shows a quantity above the line or the stock on its field', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/returns', () => failure(409, 'stock_insufficient', 'Only 37 are on hand.', 'quantity')))
    renderApp('/pharmacy/suppliers/1')
    await userEvent.click(await screen.findByRole('button', { name: 'Return to supplier' }))
    const dialog = await screen.findByRole('dialog', { name: 'Return to Test Supplies' })
    await choose(await within(dialog).findByLabelText(/^Invoice/), 'TS-0001 · TB1/PE/2026-27/00001')
    await choose(await within(dialog).findByLabelText(/^Line/), 'Test Calm Cream · batch B100')
    await within(dialog).findByText(/On hand: 37/)
    await userEvent.type(within(dialog).getByLabelText(/^Quantity/), '90')
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Too many')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Return stock' }))
    await waitFor(() => expect(within(dialog).getByLabelText(/^Quantity/)).toHaveAccessibleDescription('Only 37 are on hand.'))
  })

  it('opens with the line chosen from the invoice page', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/purchases/1')
    await userEvent.click(await screen.findByRole('button', { name: 'Return Test Calm Cream, batch B100' }))
    const dialog = await screen.findByRole('dialog', { name: 'Return to Test Supplies' })
    expect(within(dialog).getByLabelText(/^Invoice/)).toHaveDisplayValue('TS-0001 · TB1/PE/2026-27/00001')
    expect(await within(dialog).findByText(/On hand: 37/)).toBeInTheDocument()
  })
})
