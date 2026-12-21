import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from '../../test/renderApp'
import {
  at, callsTo, choose, failure, fakeFetch, INVOICE_DETAIL, INVOICES, json, MANAGER, never, on, OPTIONS, PHARMACIST, PREVIEW, PREVIOUS, signedIn, type Route,
} from './pharmacyTestData'

// F-14-T6 (Master PRD F-14-T06; PRD #86 req. 2, 7, 13; REQ-PHA-007; tech spec #86 §Screens, §Testing T6): Pharmacy › Purchases:
// the invoice list, the entry with the previous purchase and the server's totals, the invoice detail and its cancel.
// Invented data only.

function api(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/pharmacy/options', () => json(200, OPTIONS)),
    at('GET', '/pharmacy/purchases', () => json(200, INVOICES)),
    on('GET', '/pharmacy/purchases/1', () => json(200, INVOICE_DETAIL)),
    at('GET', '/pharmacy/purchases/previous', () => json(200, PREVIOUS)),
    on('POST', '/pharmacy/purchases/preview', () => json(200, PREVIEW)),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('Pharmacy › Purchases: the invoice list', () => {
  it('lists the invoices with their amount, outstanding, due date and status', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/purchases')
    const table = await screen.findByRole('table', { name: 'Supplier invoices' })
    const first = within(table).getByRole('row', { name: /TS-0001/ })
    expect(within(first).getByText('Test Supplies')).toBeInTheDocument()
    expect(within(first).getByText('₹1,714.00')).toBeInTheDocument()
    expect(within(first).getByText('₹642.00')).toBeInTheDocument()
    expect(within(first).getByText('Part paid')).toBeInTheDocument()
    expect(within(within(table).getByRole('row', { name: /TS-0002/ })).getByText('Overdue')).toBeInTheDocument()
    const cancelled = within(table).getByRole('row', { name: /TS-0003/ })
    expect(within(cancelled).getByText('Cancelled')).toBeInTheDocument()
    expect(within(cancelled).getByText('No credit period')).toBeInTheDocument()
    expect(within(first).getByRole('link', { name: 'TB1/PE/2026-27/00001' })).toHaveAttribute('href', '/pharmacy/purchases/1')
  })

  it('asks the server for one status, one supplier or a search text', async () => {
    const fetch = api(PHARMACIST)
    renderApp('/pharmacy/purchases')
    await screen.findByRole('table', { name: 'Supplier invoices' })
    await userEvent.click(screen.getByRole('button', { name: 'Overdue' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('/pharmacy/purchases?') && String(u).includes('status=overdue'))).toBe(true))
    await choose(screen.getByLabelText('Filter by supplier'), 'Test Far Traders')
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('supplier_id=2'))).toBe(true))
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search invoice or supplier' }), 'TS-0002')
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('q=TS-0002'))).toBe(true))
  })

  it('shows loading, empty and error states', async () => {
    api(PHARMACIST, at('GET', '/pharmacy/purchases', () => never()))
    const view = renderApp('/pharmacy/purchases')
    expect(await screen.findByText('Loading the invoices…')).toBeInTheDocument()
    view.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/purchases', () => json(200, { items: [], total: 0, page: 1, page_size: 20 })))
    const empty = renderApp('/pharmacy/purchases')
    expect(await screen.findByText('No supplier invoices here')).toBeInTheDocument()
    empty.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/purchases', () => failure(500, 'server_error', 'The list failed.')))
    renderApp('/pharmacy/purchases')
    expect(await screen.findByText('The invoices could not be loaded')).toBeInTheDocument()
    expect(screen.getByText('The list failed.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('hides the entry form without the purchases right', async () => {
    api(MANAGER)
    renderApp('/pharmacy/purchases')
    await screen.findByRole('table', { name: 'Supplier invoices' })
    expect(screen.queryByRole('heading', { name: 'New supplier invoice' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save invoice and add stock' })).not.toBeInTheDocument()
  })
})

async function fillEntry() {
  await screen.findByLabelText(/^Supplier \*/)
  await userEvent.selectOptions(screen.getByLabelText(/^Supplier \*/), '2')
  await userEvent.type(screen.getByLabelText(/^Invoice number/), 'FT-77')
  fireEvent.change(screen.getByLabelText(/^Invoice date/), { target: { value: '2026-12-21' } })
  await userEvent.selectOptions(screen.getByLabelText('Item, line 1'), '1')
  await userEvent.type(screen.getByLabelText('Batch, line 1'), 'B100')
  fireEvent.change(screen.getByLabelText('Expiry, line 1'), { target: { value: '2027-12-01' } })
  await userEvent.type(screen.getByLabelText('Quantity, line 1'), '10')
  await userEvent.type(screen.getByLabelText('Free quantity, line 1'), '1')
  await userEvent.type(screen.getByLabelText('Rate, line 1'), '20')
  await userEvent.type(screen.getByLabelText('MRP, line 1'), '30')
  await userEvent.type(screen.getByLabelText('Discount %, line 1'), '5')
}

describe('Pharmacy › Purchases: entering an invoice', () => {
  it('shows the item\'s GST, the previous purchase of the item and the server\'s totals', async () => {
    const fetch = api(PHARMACIST)
    renderApp('/pharmacy/purchases')
    await fillEntry()
    // The GST rate is the item master's, shown and never typed.
    expect(screen.getByLabelText('GST %, line 1')).toHaveTextContent('12')
    // The previous purchase of the focused line's item.
    const previous = await screen.findByRole('region', { name: 'Previous purchase' })
    expect(await within(previous).findByText(/Test Supplies/)).toBeInTheDocument()
    expect(within(previous).getByText(/₹30\.00/)).toBeInTheDocument()
    expect(within(previous).getByText(/₹55\.00/)).toBeInTheDocument()
    expect(callsTo(fetch, 'GET', '/pharmacy/purchases/previous?medicine_id=1')).toHaveLength(1)
    // The totals are the server preview's: inter-state, so IGST and no CGST or SGST.
    const totals = await screen.findByRole('group', { name: 'Invoice totals' })
    await waitFor(() => expect(within(totals).getByText('₹22.80')).toBeInTheDocument())
    expect(within(totals).getByText('IGST')).toBeInTheDocument()
    expect(within(totals).queryByText('CGST')).not.toBeInTheDocument()
    expect(within(totals).getByText('₹0.20')).toBeInTheDocument()
    expect(within(totals).getByText('₹213.00')).toBeInTheDocument()
    expect(within(screen.getByLabelText('Amount, line 1')).getByText('₹212.80')).toBeInTheDocument()
    const preview = callsTo(fetch, 'POST', '/pharmacy/purchases/preview').at(-1)
    expect(preview?.body).toMatchObject({
      supplier_id: 2, invoice_number: 'FT-77', invoice_date: '2026-12-21',
      lines: [{ medicine_id: 1, batch_number: 'B100', expiry: '2027-12-01', quantity: '10', free_quantity: '1', rate: '20', mrp: '30', discount_pct: '5' }],
    })
  })

  it('splits CGST and SGST when the server says the invoice is inside the state', async () => {
    const intra = { ...PREVIEW, gst_mode: 'intra', totals: { ...PREVIEW.totals, cgst: '11.40', sgst: '11.40', igst: '0.00' } }
    api(PHARMACIST, on('POST', '/pharmacy/purchases/preview', () => json(200, intra)))
    renderApp('/pharmacy/purchases')
    await fillEntry()
    const totals = await screen.findByRole('group', { name: 'Invoice totals' })
    await waitFor(() => expect(within(totals).getAllByText('₹11.40')).toHaveLength(2))
    expect(within(totals).getByText('CGST')).toBeInTheDocument()
    expect(within(totals).getByText('SGST')).toBeInTheDocument()
    expect(within(totals).queryByText('IGST')).not.toBeInTheDocument()
  })

  it('adds and removes lines, and keeps at least one', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/purchases')
    await screen.findByLabelText(/^Supplier \*/)
    expect(screen.getByRole('button', { name: 'Remove line 1' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Add line' }))
    expect(screen.getByLabelText('Batch, line 2')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Remove line 1' }))
    expect(screen.queryByLabelText('Batch, line 2')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Batch, line 1')).toBeInTheDocument()
  })

  it('saves with one request id, shows the entry number and refreshes the list', async () => {
    const saved = { invoice: { ...INVOICE_DETAIL.invoice, id: 9, entry_number: 'TB1/PE/2026-27/00009', invoice_number: 'FT-77' } }
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/purchases', () => json(201, saved)))
    renderApp('/pharmacy/purchases')
    await fillEntry()
    await userEvent.click(screen.getByRole('button', { name: 'Save invoice and add stock' }))
    expect(await screen.findByText(/TB1\/PE\/2026-27\/00009/)).toBeInTheDocument()
    const posts = callsTo(fetch, 'POST', '/pharmacy/purchases')
    expect(posts).toHaveLength(1)
    expect(posts[0]?.headers['Idempotency-Key']).toBeTruthy()
    expect(posts[0]?.body).toMatchObject({ supplier_id: 2, invoice_number: 'FT-77', lines: [{ medicine_id: 1, quantity: '10', rate: '20' }] })
    // The form is empty again for the next invoice.
    await waitFor(() => expect(screen.getByLabelText(/^Invoice number/)).toHaveValue(''))
    expect(callsTo(fetch, 'GET', '/pharmacy/purchases?page=1').length).toBeGreaterThanOrEqual(2)
  })

  it('asks for the missing fields before saving', async () => {
    const fetch = api(PHARMACIST)
    renderApp('/pharmacy/purchases')
    await screen.findByLabelText(/^Supplier \*/)
    await userEvent.click(screen.getByRole('button', { name: 'Save invoice and add stock' }))
    expect(await screen.findByText('Choose the supplier')).toBeInTheDocument()
    expect(screen.getByText('Enter the supplier invoice number')).toBeInTheDocument()
    expect(screen.getByText('Choose the item')).toBeInTheDocument()
    expect(screen.getByText('Enter the batch number')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/pharmacy/purchases')).toHaveLength(0)
  })

  it('shows a refusal on its own field', async () => {
    api(
      PHARMACIST,
      on('POST', '/pharmacy/purchases', () => failure(422, 'expiry_passed', 'This batch has already expired.', 'lines[0].expiry')),
      on('POST', '/pharmacy/purchases/preview', () => json(200, PREVIEW)),
    )
    renderApp('/pharmacy/purchases')
    await fillEntry()
    await userEvent.click(screen.getByRole('button', { name: 'Save invoice and add stock' }))
    const expiry = await screen.findByLabelText('Expiry, line 1')
    await waitFor(() => expect(expiry).toHaveAccessibleDescription('This batch has already expired.'))
    expect(expiry).toBeInvalid()
  })

  it('shows the duplicate invoice number on the number field', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/purchases', () => failure(409, 'invoice_duplicate', 'This supplier invoice number has already been entered for this supplier.', 'invoice_number')))
    renderApp('/pharmacy/purchases')
    await fillEntry()
    await userEvent.click(screen.getByRole('button', { name: 'Save invoice and add stock' }))
    await waitFor(() => expect(screen.getByLabelText(/^Invoice number/)).toHaveAccessibleDescription('This supplier invoice number has already been entered for this supplier.'))
  })

  it('names a branch without a state', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/purchases/preview', () => failure(409, 'branch_state_missing', 'This branch has no state, so the GST split cannot be decided. Set it in Branches.')))
    renderApp('/pharmacy/purchases')
    await fillEntry()
    expect(await screen.findByText(/This branch has no state/)).toBeInTheDocument()
  })
})

describe('Pharmacy › Purchases: the invoice detail', () => {
  it('shows the lines, the totals, the returns and the payments applied', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/purchases/1')
    expect(await screen.findByRole('heading', { name: 'Invoice TS-0001' })).toBeInTheDocument()
    const lines = screen.getByRole('table', { name: 'Invoice lines' })
    expect(within(lines).getByText('Test Calm Cream')).toBeInTheDocument()
    expect(within(lines).getByText('B100')).toBeInTheDocument()
    expect(within(lines).getByText('₹1,433.60')).toBeInTheDocument()
    const totals = screen.getByRole('group', { name: 'Invoice totals' })
    expect(within(totals).getByText('₹1,714.00')).toBeInTheDocument()
    expect(within(totals).getAllByText('₹91.80')).toHaveLength(2)
    expect(within(screen.getByRole('table', { name: 'Returns to the supplier' })).getByText('Test damaged in transit')).toBeInTheDocument()
    expect(within(screen.getByRole('table', { name: 'Payments applied' })).getByText('TB1/SP/2026-27/00001')).toBeInTheDocument()
    expect(screen.getByText('₹642.00')).toBeInTheDocument()
  })

  it('cancels with a reason, the version it saw and one request id', async () => {
    const cancelled = { invoice: { ...INVOICE_DETAIL.invoice, status: 'cancelled', display_status: 'cancelled', version: 4 } }
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/purchases/1/cancel', () => json(200, cancelled)))
    renderApp('/pharmacy/purchases/1')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel invoice' }))
    const dialog = await screen.findByRole('dialog', { name: 'Cancel invoice TS-0001' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this invoice' }))
    expect(await within(dialog).findByText('Enter the reason')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/pharmacy/purchases/1/cancel')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Entered against the wrong supplier')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this invoice' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/pharmacy/purchases/1/cancel')).toHaveLength(1))
    const call = callsTo(fetch, 'POST', '/pharmacy/purchases/1/cancel')[0]
    expect(call?.body).toEqual({ version: 3, reason: 'Entered against the wrong supplier' })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/The invoice was cancelled/)).toBeInTheDocument()
  })

  it('says why a cancel is refused', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/purchases/1/cancel', () => failure(409, 'invoice_stock_used', 'Stock from this invoice has been used, so it cannot be cancelled.')))
    renderApp('/pharmacy/purchases/1')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel invoice' }))
    const dialog = await screen.findByRole('dialog', { name: 'Cancel invoice TS-0001' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Wrong entry')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this invoice' }))
    expect(await within(dialog).findByText('Stock from this invoice has been used, so it cannot be cancelled.')).toBeInTheDocument()
  })

  it('hides the cancel and return buttons without their rights, and for a cancelled invoice', async () => {
    api(MANAGER)
    const view = renderApp('/pharmacy/purchases/1')
    await screen.findByRole('heading', { name: 'Invoice TS-0001' })
    expect(screen.queryByRole('button', { name: 'Cancel invoice' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Return Test Calm Cream/ })).not.toBeInTheDocument()
    view.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, on('GET', '/pharmacy/purchases/1', () => json(200, { ...INVOICE_DETAIL, invoice: { ...INVOICE_DETAIL.invoice, status: 'cancelled', display_status: 'cancelled', cancelled_reason: 'Wrong entry' } })))
    renderApp('/pharmacy/purchases/1')
    await screen.findByRole('heading', { name: 'Invoice TS-0001' })
    expect(screen.getByText(/Wrong entry/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel invoice' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Return Test Calm Cream/ })).not.toBeInTheDocument()
  })

  it('shows a loading and an error state, and not found for an unknown invoice', async () => {
    api(PHARMACIST, on('GET', '/pharmacy/purchases/1', () => never()))
    const view = renderApp('/pharmacy/purchases/1')
    expect(await screen.findByText('Loading the invoice…')).toBeInTheDocument()
    view.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, on('GET', '/pharmacy/purchases/1', () => failure(404, 'not_found', 'This supplier invoice was not found.')))
    renderApp('/pharmacy/purchases/1')
    expect(await screen.findByText('This supplier invoice was not found.')).toBeInTheDocument()
  })

  it('says not found for an invoice address that is not a number, instead of loading forever', async () => {
    for (const bad of ['abc', '1.5']) {
      const fetch = api(PHARMACIST)
      const view = renderApp(`/pharmacy/purchases/${bad}`)
      expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
      expect(screen.queryByText('Loading the invoice…')).not.toBeInTheDocument()
      expect(fetch.mock.calls.some(([u]) => /\/pharmacy\/purchases\/(NaN|abc|1\.5)/.test(String(u)))).toBe(false)
      view.unmount()
      vi.unstubAllGlobals()
    }
  })
})
