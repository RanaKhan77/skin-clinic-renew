import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { visibleMenu } from '../../components/layout/menu'
import { AuthProvider } from '../../lib/auth'
import { makeQueryClient } from '../../lib/queryClient'
import { BILL, CLOSE, CONSULT_BILL, DAY, HISTORY, LIST_ITEM, OPTIONS, OUTSTANDING, VISITS } from '../../test/billingFixtures'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'
import { OpSlipDialog } from '../reception/OpSlip'
import { rupees } from '../../lib/money'
import { addPaise, fromPaise, isMoneyText, toPaise } from './money'

// F-11-T7 (Master PRD F-11-T07; PRD #95 req. 12, 22; REQ-BIL-004): Reception > Billing, New procedure bill, Bill, Payments,
// Patient bills and Day close. The server works out every amount; the screens show it and ask. Invented data only.

const VIEW = 'billing.view'
const ALL = [VIEW, 'billing.print', 'billing.create', 'billing.edit', 'billing.collect', 'billing.cancel', 'billing.refunds.approve', 'billing.expenses', 'billing.dayclose', 'patients.view', 'journeys.view']
const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response

const JOURNEYS = { items: [{ id: 301, label: 'Test Acne Peel', doctor: 'Dr. Test Doctor', start_date: '2026-12-01', branch_id: 11 }] }
const common = (perms: string[] = ALL): Route[] => [
  signedIn(perms),
  at('GET', '/billing/options', () => json(200, OPTIONS)),
  at('GET', '/billing/day-close', () => json(200, DAY)),
  at('GET', '/reception/options', () => json(200, { doctors: [{ id: 21, name: 'Dr. Test Doctor', department_id: 31 }], page_size: 20 })),
]
const withoutDay = (perms: string[] = ALL): Route[] => common(perms).filter((_, i) => i !== 2)

afterEach(() => vi.unstubAllGlobals())

describe('money helpers keep decimal strings', () => {
  it('formats strings without turning them into numbers', () => {
    expect(rupees('2500.5')).toBe('₹\u00a02,500.50')
    expect(rupees('1234567.00')).toBe('₹\u00a012,34,567.00')
    expect(rupees('-0.50')).toBe('-₹\u00a00.50')
    expect(rupees(null)).toBe('—')
    expect(rupees('99999999999999.99')).toBe('₹\u00a09,99,99,99,99,99,999.99')
  })
  it('accepts money text of at most two places', () => {
    expect(isMoneyText('12')).toBe(true)
    expect(isMoneyText('12.5')).toBe(true)
    expect(isMoneyText('12.345')).toBe(false)
    expect(isMoneyText('1e3')).toBe(false)
    expect(isMoneyText('')).toBe(false)
  })
  it('adds exactly in paise', () => {
    expect(fromPaise(addPaise(toPaise('0.10'), toPaise('0.20')))).toBe('0.30')
    expect(fromPaise(toPaise('1360'))).toBe('1360.00')
  })
})

describe('menu: the Money group', () => {
  it('shows Billing, Payments and Day close by permission', () => {
    const labels = (perms: string[]) => visibleMenu((p) => perms.includes(p), false).flatMap((g) => g.items.map((i) => i.label))
    expect(labels([VIEW])).toEqual(expect.arrayContaining(['Billing', 'Payments', 'Day close']))
    expect(labels(['patients.view'])).not.toContain('Billing')
    expect(visibleMenu((p) => p === VIEW, false).find((g) => g.items.some((i) => i.label === 'Billing'))?.title).toBe('Money')
  })
})

describe('Reception > Billing', () => {
  const billingRoutes = (...more: Route[]) => [...more, at('GET', '/billing/visits', () => json(200, VISITS)), ...common()]

  it('lists the visits to bill and creates the consultation bill with one request id', async () => {
    const f = fakeFetch(
      ...billingRoutes(
        on('POST', '/billing/bills/consultation', () => json(201, { ...CONSULT_BILL, created: true })),
        at('GET', '/billing/bills/702', () => json(200, CONSULT_BILL)),
      ),
    )
    renderApp('/reception/billing')
    expect(await screen.findByRole('heading', { name: 'Billing' })).toBeInTheDocument()
    const row = await screen.findByRole('row', { name: /OP000012/ })
    expect(row).toHaveTextContent('Test Patient One')
    expect(row).toHaveTextContent('₹ 200.00')
    expect(row).toHaveTextContent('₹ 500.00')
    await userEvent.click(within(row).getByRole('button', { name: /Create consultation bill/ }))
    expect(await screen.findByRole('heading', { name: /Bill TB1\/CB\/26-27\/0001/ })).toBeInTheDocument()
    const calls = callsTo(f, 'POST', '/billing/bills/consultation')
    expect(calls).toHaveLength(1)
    expect(calls[0]!.body).toEqual({ visit_id: 501 })
    expect(calls[0]!.headers['Idempotency-Key']).toBeTruthy()
  })

  it('says a free revisit has nothing to bill and still offers a procedure bill', async () => {
    fakeFetch(...billingRoutes())
    renderApp('/reception/billing')
    const row = await screen.findByRole('row', { name: /OP000013/ })
    expect(within(row).queryByRole('button', { name: /Create consultation bill/ })).toBeNull()
    expect(row).toHaveTextContent('Free revisit')
    expect(within(row).getByRole('button', { name: /New procedure bill/ })).toBeInTheDocument()
  })

  it('offers no bill action to a user without billing.create', async () => {
    fakeFetch(at('GET', '/billing/visits', () => json(200, VISITS)), ...common([VIEW]))
    renderApp('/reception/billing')
    await screen.findByRole('row', { name: /OP000012/ })
    expect(screen.queryByRole('button', { name: /Create consultation bill/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /New procedure bill/ })).toBeNull()
  })

  it('shows the visits tab loading, empty and error states', async () => {
    fakeFetch(at('GET', '/billing/visits', never), ...common())
    const first = renderApp('/reception/billing')
    expect(await screen.findByText('Loading visits…')).toBeInTheDocument()
    first.unmount()
    fakeFetch(at('GET', '/billing/visits', () => json(200, { ...VISITS, items: [], total: 0 })), ...common())
    const second = renderApp('/reception/billing')
    expect(await screen.findByText('No visits to bill')).toBeInTheDocument()
    second.unmount()
    let calls = 0
    fakeFetch(at('GET', '/billing/visits', () => (++calls === 1 ? failure(500, 'server_error', 'The server had a problem.') : json(200, VISITS))), ...common())
    renderApp('/reception/billing')
    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('row', { name: /OP000012/ })).toBeInTheDocument()
  })

  it('Today lists bills with status and balance, linking to the bill', async () => {
    const f = fakeFetch(at('GET', '/billing/bills', () => json(200, { items: [LIST_ITEM], total: 1, page: 1, page_size: 20 })), ...common())
    renderApp('/reception/billing?tab=today')
    const row = await screen.findByRole('row', { name: /TB1\/PB\/26-27\/0001/ })
    expect(row).toHaveTextContent('Unpaid')
    expect(row).toHaveTextContent('₹ 2,360.00')
    expect(f.mock.calls.some(([u]) => String(u).includes('/billing/bills?') && String(u).includes('tab=today'))).toBe(true)
    expect(within(row).getByRole('link', { name: 'TB1/PB/26-27/0001' })).toHaveAttribute('href', '/reception/billing/bills/701')
  })

  it('Outstanding lists balances and the on-account money, and filters by doctor', async () => {
    const f = fakeFetch(at('GET', '/billing/outstanding', () => json(200, OUTSTANDING)), ...common())
    renderApp('/reception/billing?tab=outstanding')
    const row = await screen.findByRole('row', { name: /TB1\/PB\/26-27\/0001/ })
    expect(row).toHaveTextContent('Part paid')
    expect(row).toHaveTextContent('₹ 1,360.00')
    expect(await screen.findByText(/On account/)).toHaveTextContent('₹ 150.00')
    await userEvent.selectOptions(await screen.findByLabelText('Doctor'), 'Dr. Test Doctor')
    await waitFor(() => expect(f.mock.calls.some(([u]) => String(u).includes('doctor_id=21'))).toBe(true))
  })

  it('All shows an empty state with no bills', async () => {
    fakeFetch(at('GET', '/billing/bills', () => json(200, { items: [], total: 0, page: 1, page_size: 20 })), ...common())
    renderApp('/reception/billing?tab=all')
    expect(await screen.findByText('No bills found')).toBeInTheDocument()
  })

  it('the aside shows today by payment mode from the day figures, with a link to Day close', async () => {
    fakeFetch(...billingRoutes())
    renderApp('/reception/billing')
    const aside = await screen.findByRole('region', { name: 'Today by payment mode' })
    expect(await within(aside).findByText('Cash')).toBeInTheDocument()
    expect(aside).toHaveTextContent('₹ 2,000.00')
    expect(aside).toHaveTextContent('Collected')
    expect(aside).toHaveTextContent('₹ 3,000.00')
    expect(within(aside).getByRole('link', { name: 'Day close' })).toHaveAttribute('href', '/reception/day-close')
  })

  it('the Money menu opens Billing', async () => {
    fakeFetch(...billingRoutes())
    renderApp('/')
    await userEvent.click(await within(await screen.findByRole('navigation', { name: 'Main menu' })).findByRole('link', { name: 'Billing' }))
    expect(await screen.findByRole('heading', { name: 'Billing' })).toBeInTheDocument()
  })
})

describe('New procedure bill', () => {
  const PREVIEW = {
    bill_date: '2026-12-21', gross: '2000.00', discount: '0.00', taxable: '2000.00', cgst: '180.00', sgst: '180.00', igst: '0.00', cess: '0.00',
    net: '2360.00', round_off: '0.00', total: '2360.00', total_in_words: 'Rupees Two Thousand Three Hundred Sixty Only', lines: [BILL.lines[0]],
  }
  const formRoutes = (...more: Route[]): Route[] => [
    ...more,
    at('GET', '/billing/visits', () => json(200, VISITS)),
    at('GET', '/journeys/active', () => json(200, JOURNEYS)),
    ...common(),
  ]
  const open = () => renderApp('/reception/billing/new?visit=501&date=2026-12-21')
  async function chooseProcedure() {
    await screen.findByRole('heading', { name: 'New procedure bill' })
    const line = await screen.findByRole('group', { name: 'Line 1' })
    await userEvent.selectOptions(within(line).getByLabelText('Procedure'), 'Test Acne Peel')
    return line
  }

  it('shows the visit and patient, the journey picker, and totals from the server preview', async () => {
    const f = fakeFetch(...formRoutes(at('POST', '/billing/bills/preview', () => json(200, PREVIEW))))
    open()
    const line = await chooseProcedure()
    expect(screen.getByText(/Test Patient One/)).toBeInTheDocument()
    await userEvent.selectOptions(await within(line).findByLabelText('Journey'), '301')
    const totals = await screen.findByRole('group', { name: 'Bill totals' })
    await waitFor(() => expect(totals).toHaveTextContent('₹ 2,360.00'))
    expect(totals).toHaveTextContent('Rupees Two Thousand Three Hundred Sixty Only')
    const sent = callsTo(f, 'POST', '/billing/bills/preview').at(-1)!.body
    expect(sent.visit_id).toBe(501)
    expect(sent.lines[0]).toMatchObject({ procedure_master_id: 61, journey_id: 301, quantity: '1', entry_mode: 'exclusive' })
  })

  it('sends a percent, an amount or a corporate discount as the line asks', async () => {
    const f = fakeFetch(...formRoutes(at('POST', '/billing/bills/preview', () => json(200, PREVIEW))))
    open()
    const line = await chooseProcedure()
    const last = () => callsTo(f, 'POST', '/billing/bills/preview').at(-1)!.body.lines[0]
    await userEvent.selectOptions(within(line).getByLabelText('Discount'), 'Percent')
    await userEvent.type(within(line).getByLabelText('Discount percent'), '5')
    await waitFor(() => expect(last()).toMatchObject({ discount_pct: '5' }))
    await userEvent.selectOptions(within(line).getByLabelText('Discount'), 'Amount')
    await userEvent.type(within(line).getByLabelText('Discount amount'), '100.50')
    await waitFor(() => expect(last()).toMatchObject({ discount_amount: '100.50' }))
    expect(last().discount_pct).toBeUndefined()
    await userEvent.selectOptions(within(line).getByLabelText('Discount'), 'Corporate')
    await userEvent.selectOptions(within(line).getByLabelText('Corporate discount'), 'Test Corporate')
    await waitFor(() => expect(last()).toMatchObject({ corporate_discount_id: 5 }))
  })

  it('shows the discount limit refusal on the line it names', async () => {
    fakeFetch(...formRoutes(at('POST', '/billing/bills/preview', () => failure(422, 'discount_over_limit', 'Your discount limit is 10%.', 'lines.0.discount'))))
    open()
    const line = await chooseProcedure()
    await userEvent.selectOptions(within(line).getByLabelText('Discount'), 'Percent')
    await userEvent.type(within(line).getByLabelText('Discount percent'), '50')
    expect(await within(line).findByText('Your discount limit is 10%.')).toBeInTheDocument()
    expect(within(line).getByLabelText('Discount percent')).toHaveAttribute('aria-invalid', 'true')
  })

  it('saves with one request id and opens the bill', async () => {
    const f = fakeFetch(
      ...formRoutes(
        at('POST', '/billing/bills/preview', () => json(200, PREVIEW)),
        at('POST', '/billing/bills/procedure', () => json(201, { ...BILL, created: true })),
        at('GET', '/billing/bills/701', () => json(200, BILL)),
      ),
    )
    open()
    const line = await chooseProcedure()
    await userEvent.selectOptions(await within(line).findByLabelText('Journey'), '301')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('heading', { name: /Bill TB1\/PB\/26-27\/0001/ })).toBeInTheDocument()
    const calls = callsTo(f, 'POST', '/billing/bills/procedure')
    expect(calls).toHaveLength(1)
    expect(calls[0]!.headers['Idempotency-Key']).toBeTruthy()
    expect(calls[0]!.body.lines[0]).toMatchObject({ procedure_master_id: 61, journey_id: 301, quantity: '1' })
  })

  it('Save and print records the print copy', async () => {
    const f = fakeFetch(
      ...formRoutes(
        at('POST', '/billing/bills/preview', () => json(200, PREVIEW)),
        at('POST', '/billing/bills/procedure', () => json(201, { ...BILL, created: true })),
        at('POST', '/billing/prints', () => failure(500, 'server_error', 'The server had a problem.')),
        at('GET', '/billing/bills/701', () => json(200, BILL)),
      ),
    )
    open()
    await chooseProcedure()
    await userEvent.click(screen.getByRole('button', { name: 'Save and print' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/prints')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/prints')[0]!.body).toEqual({ kind: 'procedure_bill', id: 701, purpose: 'print' })
  })

  it('asks for the payment head where the setting requires it, before any request', async () => {
    const f = fakeFetch(
      ...formRoutes(at('POST', '/billing/bills/preview', () => json(200, PREVIEW)), at('GET', '/billing/options', () => json(200, { ...OPTIONS, payment_head_required: true }))),
    )
    open()
    await chooseProcedure()
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Choose the payment head.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/billing/bills/procedure')).toHaveLength(0)
  })

  it('needs a procedure on every line before saving', async () => {
    const f = fakeFetch(...formRoutes())
    open()
    await screen.findByRole('group', { name: 'Line 1' })
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Choose the procedure.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/billing/bills/procedure')).toHaveLength(0)
  })

  it('shows an error when the visit is not found', async () => {
    fakeFetch(at('GET', '/billing/visits', () => json(200, { ...VISITS, items: [] })), at('GET', '/journeys/active', () => json(200, JOURNEYS)), ...common())
    renderApp('/reception/billing/new?visit=999&date=2026-12-21')
    expect(await screen.findByText('This visit was not found for the day.')).toBeInTheDocument()
  })
})

describe('Bill', () => {
  const open = (bill: unknown, perms = ALL, extra: Route[] = []) => {
    const f = fakeFetch(...extra, at('GET', '/billing/bills/701', () => json(200, bill)), ...common(perms))
    renderApp('/reception/billing/bills/701')
    return f
  }

  it('shows the lines, the stored totals with words, status and what the user may do', async () => {
    open({
      ...BILL, status: 'part_paid', received: '1000.00', balance: '1360.00', round_off: '-0.50', edit_count: 1,
      allocations: [{ id: 1, payment_id: 801, receipt_number: 'TB1/RC/26-27/0001', paid_at: '2026-12-21T05:30:00Z', allocated_on: '2026-12-21', amount: '1000.00', modes: [{ name: 'Cash', amount: '1000.00' }] }],
      refunds: [{ id: 3, refund_number: 'TB1/RC/26-27/0003', refunded_at: '2026-12-21T07:00:00Z', amount: '100.00', mode: 'Cash', reason: 'Sample', approved_by: 'Test Manager' }],
      versions: [{ number: 1, reason: 'Sample correction', edited_at: '2026-12-21T05:10:00Z', edited_by: 'Test Reception' }],
    })
    expect(await screen.findByRole('heading', { name: /Bill TB1\/PB\/26-27\/0001/ })).toBeInTheDocument()
    expect(screen.getByText('Part paid')).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /Test Acne Peel/ })).toHaveTextContent('999311')
    const totals = screen.getByRole('group', { name: 'Bill totals' })
    expect(totals).toHaveTextContent('-₹ 0.50')
    expect(totals).toHaveTextContent('Rupees Two Thousand Three Hundred Sixty Only')
    expect(screen.getByRole('region', { name: 'Payments applied' })).toHaveTextContent('TB1/RC/26-27/0001')
    expect(screen.getByRole('region', { name: 'Refunds' })).toHaveTextContent('Test Manager')
    expect(screen.getByRole('region', { name: 'Earlier versions' })).toHaveTextContent('Sample correction')
    expect(screen.getByRole('link', { name: 'Take payment' })).toHaveAttribute('href', '/reception/payments?patient=101')
    expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel bill' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Refund' })).toBeNull()
    expect(screen.getByRole('group', { name: 'Print the bill' })).toBeInTheDocument()
  })

  it('shows only the actions the server allows', async () => {
    open({ ...BILL, can: { print: false, edit: false, cancel: false, collect: false, refund: false } })
    await screen.findByRole('heading', { name: /Bill TB1/ })
    for (const name of ['Edit', 'Cancel bill', 'Refund']) expect(screen.queryByRole('button', { name })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Take payment' })).toBeNull()
    expect(screen.queryByRole('group', { name: 'Print the bill' })).toBeNull()
  })

  it('a cancelled bill shows its mark and reason and no actions', async () => {
    open({ ...BILL, status: 'cancelled', cancel_reason: 'Wrong patient', cancelled_by: 'Test Manager', cancelled_at: '2026-12-21T06:00:00Z', balance: '0.00', can: { print: true, edit: false, cancel: false, collect: false, refund: false } })
    expect(await screen.findByText('Cancelled')).toBeInTheDocument()
    expect(screen.getByText(/Wrong patient/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel bill' })).toBeNull()
  })

  it('cancel needs a reason, then posts the version and the reason', async () => {
    const f = open(BILL, ALL, [at('POST', '/billing/bills/701/cancel', () => json(200, { ...BILL, status: 'cancelled' }))])
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel bill' }))
    const dialog = await screen.findByRole('dialog', { name: 'Cancel bill' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this bill' }))
    expect(await within(dialog).findByText('Enter the reason for the cancel.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/billing/bills/701/cancel')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Wrong patient')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this bill' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/bills/701/cancel')).toHaveLength(1))
    const call = callsTo(f, 'POST', '/billing/bills/701/cancel')[0]!
    expect(call.body).toEqual({ version: 1, reason: 'Wrong patient' })
    expect(call.headers['Idempotency-Key']).toBeTruthy()
  })

  it('shows the server refusal of a cancel in the dialog', async () => {
    open(BILL, ALL, [at('POST', '/billing/bills/701/cancel', () => failure(409, 'cancel_window_passed', 'The cancel window has passed.'))])
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel bill' }))
    const dialog = await screen.findByRole('dialog', { name: 'Cancel bill' })
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Late')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this bill' }))
    expect(await within(dialog).findByText('The cancel window has passed.')).toBeInTheDocument()
  })

  it('refund needs a reason and sends the amount as text', async () => {
    const paid = { ...BILL, status: 'paid', received: '2360.00', balance: '0.00', can: { ...BILL.can, refund: true } }
    const f = open(paid, ALL, [at('POST', '/billing/bills/701/refunds', () => json(201, { id: 5, refund_number: 'TB1/RC/26-27/0005', amount: '500.00', bill: { id: 701, status: 'part_paid', balance: '500.00', version: 3 } }))])
    await userEvent.click(await screen.findByRole('button', { name: 'Refund' }))
    const dialog = await screen.findByRole('dialog', { name: 'Refund' })
    await userEvent.type(within(dialog).getByLabelText('Amount'), '500')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record refund' }))
    expect(await within(dialog).findByText('Enter the reason for the refund.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/billing/bills/701/refunds')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Service not done')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record refund' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/bills/701/refunds')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/bills/701/refunds')[0]!.body).toMatchObject({ amount: '500', payment_mode_id: 1, reason: 'Service not done' })
  })

  it('edit of a consultation bill needs a reason and puts the version with the fee lines', async () => {
    const f = fakeFetch(
      at('GET', '/billing/bills/702', () => json(200, CONSULT_BILL)),
      at('PUT', '/billing/bills/702', () => json(200, { ...CONSULT_BILL })),
      ...common(),
    )
    renderApp('/reception/billing/bills/702')
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit bill' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save the edit' }))
    expect(await within(dialog).findByText('Enter the reason for the edit.')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Fee corrected')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save the edit' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/billing/bills/702')).toHaveLength(1))
    expect(callsTo(f, 'PUT', '/billing/bills/702')[0]!.body).toMatchObject({ version: 1, reason: 'Fee corrected', lines: [{ item_kind: 'registration' }, { item_kind: 'consultation' }] })
  })

  it('edit of a procedure bill opens the procedure form with the lines filled in', async () => {
    fakeFetch(at('GET', '/billing/visits', () => json(200, VISITS)), at('GET', '/journeys/active', () => json(200, JOURNEYS)), at('GET', '/billing/bills/701', () => json(200, BILL)), ...common())
    renderApp('/reception/billing/bills/701')
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    expect(await screen.findByRole('heading', { name: 'Edit procedure bill' })).toBeInTheDocument()
    expect(await screen.findByLabelText('Procedure')).toHaveValue('61')
  })

  it('shows loading and not found states', async () => {
    fakeFetch(at('GET', '/billing/bills/701', never), ...common())
    const first = renderApp('/reception/billing/bills/701')
    expect(await screen.findByText('Loading the bill…')).toBeInTheDocument()
    first.unmount()
    fakeFetch(at('GET', '/billing/bills/701', () => failure(404, 'not_found', 'Record not found.')), ...common())
    renderApp('/reception/billing/bills/701')
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
  })
})

describe('Reception > Payments', () => {
  const PATIENT = { id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', mobile: '+919000000001', is_active: true, version: 1, closed_into: null, closed_at: null, closed_records: [], documents: [] }
  const TODAY_PAYMENTS = { items: [{ id: 801, receipt_number: 'TB1/RC/26-27/0001', branch_id: 11, paid_at: '2026-12-21T05:30:00Z', paid_on: '2026-12-21', patient: LIST_ITEM.patient, amount: '1150.00', allocated: '1000.00', on_account: '150.00', modes: ['Cash'], version: 1 }], total: 1, page: 1, page_size: 20 }
  const routes = (...more: Route[]): Route[] => [
    ...more,
    at('GET', '/patients/101', () => json(200, PATIENT)),
    at('GET', '/billing/outstanding', () => json(200, OUTSTANDING)),
    at('GET', '/billing/payments', () => json(200, TODAY_PAYMENTS)),
    ...common(),
  ]
  const RECEIPT = { id: 802, receipt_number: 'TB1/RC/26-27/0004', patient_id: 101, paid_on: '2026-12-21', amount: '1500.00', allocated: '1500.00', on_account: '0.00', version: 1, bills: [] }

  it('allocates oldest first from the modes, keeps references for the modes that need them, and saves', async () => {
    const f = fakeFetch(...routes(on('POST', '/billing/payments', () => json(201, RECEIPT))))
    renderApp('/reception/payments?patient=101')
    expect(await screen.findByRole('heading', { name: 'Payments' })).toBeInTheDocument()
    const bills = await screen.findByRole('table', { name: 'Bills to settle' })
    expect(within(bills).getByRole('row', { name: /TB1\/PB\/26-27\/0001/ })).toHaveTextContent('₹ 1,360.00')
    expect(screen.getByText(/On account/)).toHaveTextContent('₹ 150.00')
    const mode1 = screen.getByRole('group', { name: 'Payment mode 1' })
    await userEvent.type(within(mode1).getByLabelText('Amount'), '1000')
    await userEvent.click(screen.getByRole('button', { name: 'Add mode' }))
    const mode2 = screen.getByRole('group', { name: 'Payment mode 2' })
    await userEvent.selectOptions(within(mode2).getByLabelText('Mode'), 'Card')
    await userEvent.type(within(mode2).getByLabelText(/Reference/), '4321')
    await userEvent.type(within(mode2).getByLabelText('Amount'), '500')
    expect(within(bills).getByLabelText('Apply to TB1/PB/26-27/0001')).toHaveValue('1360.00')
    expect(within(bills).getByLabelText('Apply to TB1/CB/26-27/0002')).toHaveValue('140.00')
    await userEvent.click(screen.getByRole('button', { name: 'Save payment' }))
    expect(await screen.findByRole('region', { name: 'Receipt' })).toHaveTextContent('TB1/RC/26-27/0004')
    const call = callsTo(f, 'POST', '/billing/payments')[0]!
    expect(call.headers['Idempotency-Key']).toBeTruthy()
    expect(call.body).toEqual({
      patient_id: 101,
      modes: [{ payment_mode_id: 1, amount: '1000' }, { payment_mode_id: 2, amount: '500', reference: '4321' }],
      allocations: [{ bill_id: 701, amount: '1360.00' }, { bill_id: 703, amount: '140.00' }],
    })
    expect(within(screen.getByRole('region', { name: 'Receipt' })).getByRole('group', { name: 'Print the receipt' })).toBeInTheDocument()
  })

  it('lets the allocation be edited and shows the rest as on account', async () => {
    const f = fakeFetch(...routes(on('POST', '/billing/payments', () => json(201, RECEIPT))))
    renderApp('/reception/payments?patient=101')
    const mode1 = await screen.findByRole('group', { name: 'Payment mode 1' })
    await userEvent.type(within(mode1).getByLabelText('Amount'), '1000')
    const field = screen.getByLabelText('Apply to TB1/PB/26-27/0001')
    await userEvent.clear(field)
    await userEvent.type(field, '400')
    expect(screen.getByLabelText('Apply to TB1/CB/26-27/0002')).toHaveValue('0.00')
    expect(screen.getByText(/Left on account/)).toHaveTextContent('₹ 600.00')
    await userEvent.click(screen.getByRole('button', { name: 'Save payment' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/payments')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/payments')[0]!.body.allocations).toEqual([{ bill_id: 701, amount: '400' }])
  })

  it('asks for the reference of a card before any request', async () => {
    const f = fakeFetch(...routes())
    renderApp('/reception/payments?patient=101')
    const mode1 = await screen.findByRole('group', { name: 'Payment mode 1' })
    await userEvent.selectOptions(within(mode1).getByLabelText('Mode'), 'Card')
    await userEvent.type(within(mode1).getByLabelText('Amount'), '100')
    await userEvent.click(screen.getByRole('button', { name: 'Save payment' }))
    expect(await screen.findByText('Enter the reference for Card.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/billing/payments')).toHaveLength(0)
  })

  it('shows a server refusal of the payment', async () => {
    fakeFetch(...routes(on('POST', '/billing/payments', () => failure(409, 'day_closed', 'This day is closed. An administrator can reopen it.'))))
    renderApp('/reception/payments?patient=101')
    const mode1 = await screen.findByRole('group', { name: 'Payment mode 1' })
    await userEvent.type(within(mode1).getByLabelText('Amount'), '100')
    await userEvent.click(screen.getByRole('button', { name: 'Save payment' }))
    expect(await screen.findByText('This day is closed. An administrator can reopen it.')).toBeInTheDocument()
  })

  it('lists today’s payments and applies on-account money later', async () => {
    const f = fakeFetch(
      ...routes(
        at('GET', '/billing/payments/801', () => json(200, { ...TODAY_PAYMENTS.items[0], modes: [], allocations: [], can: { apply: true } })),
        on('POST', '/billing/payments/801/allocations', () => json(200, { ...RECEIPT, id: 801, on_account: '0.00' })),
      ),
    )
    renderApp('/reception/payments')
    const row = await screen.findByRole('row', { name: /TB1\/RC\/26-27\/0001/ })
    expect(row).toHaveTextContent('₹ 150.00')
    await userEvent.click(within(row).getByRole('button', { name: /Apply on account/ }))
    const dialog = await screen.findByRole('dialog', { name: /Apply on-account money/ })
    await userEvent.type(await within(dialog).findByLabelText('Apply to TB1/PB/26-27/0001'), '150')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/payments/801/allocations')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/payments/801/allocations')[0]!.body).toEqual({ version: 1, allocations: [{ bill_id: 701, amount: '150' }] })
  })

  it('asks for a patient first, and shows an empty state when nothing is owed', async () => {
    fakeFetch(...routes())
    const first = renderApp('/reception/payments')
    expect(await screen.findByLabelText('Find a patient')).toBeInTheDocument()
    first.unmount()
    fakeFetch(...routes(at('GET', '/billing/outstanding', () => json(200, { items: [], on_account: [], total: 0, page: 1, page_size: 20 }))))
    renderApp('/reception/payments?patient=101')
    expect(await screen.findByText('Nothing is outstanding for this patient')).toBeInTheDocument()
  })
})

describe('Patient bills', () => {
  it('lists the bills, payments and refunds with status and balance, each printable', async () => {
    fakeFetch(at('GET', '/billing/patients/101/history', () => json(200, HISTORY)), ...common())
    renderApp('/reception/patients/101/bills')
    expect(await screen.findByRole('heading', { name: /Bills · Test Patient One/ })).toBeInTheDocument()
    const bills = screen.getByRole('table', { name: 'Bills' })
    expect(within(bills).getByRole('row', { name: /TB1\/PB\/26-27\/0001/ })).toHaveTextContent('Part paid')
    expect(bills).toHaveTextContent('₹ 1,360.00')
    expect(screen.getByRole('table', { name: 'Payments' })).toHaveTextContent('TB1/RC/26-27/0001')
    expect(screen.getByRole('table', { name: 'Refunds' })).toHaveTextContent('TB1/RC/26-27/0002')
    expect(screen.getAllByRole('button', { name: 'Print' }).length).toBeGreaterThanOrEqual(3)
    expect(screen.getByText(/Outstanding/)).toHaveTextContent('₹ 1,360.00')
  })

  it('shows empty and error states', async () => {
    fakeFetch(at('GET', '/billing/patients/101/history', () => json(200, { ...HISTORY, bills: [], payments: [], refunds: [], outstanding: '0.00', on_account: '0.00' })), ...common())
    const first = renderApp('/reception/patients/101/bills')
    expect(await screen.findByText('No bills yet')).toBeInTheDocument()
    first.unmount()
    fakeFetch(at('GET', '/billing/patients/101/history', () => failure(404, 'not_found', 'Record not found.')), ...common())
    renderApp('/reception/patients/101/bills')
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
  })
})

describe('Reception > Day close', () => {
  const open = (day: unknown, ...more: Route[]) => {
    const f = fakeFetch(...more, at('GET', '/billing/day-close', () => json(200, day)), ...withoutDay())
    renderApp('/reception/day-close')
    return f
  }

  it('shows the day’s collections, refunds, expenses, expected cash and transactions from the server', async () => {
    open(DAY)
    expect(await screen.findByRole('heading', { name: 'Day close' })).toBeInTheDocument()
    expect(await screen.findByText('Open')).toBeInTheDocument()
    const cash = screen.getByRole('region', { name: 'Collections and cash' })
    expect(cash).toHaveTextContent('₹ 2,000.00')
    expect(cash).toHaveTextContent('Expected cash')
    expect(cash).toHaveTextContent('₹ 2,850.00')
    expect(screen.getByRole('table', { name: 'Petty expenses' })).toHaveTextContent('Test Courier')
    expect(screen.getByRole('table', { name: 'Transactions of the day' })).toHaveTextContent('TB1/RC/26-27/0001')
    expect(screen.getByText(/carried from the close of 20 Dec 2026/)).toBeInTheDocument()
  })

  it('adds an expense with the amount as text', async () => {
    const f = open(DAY, on('POST', '/billing/expenses', () => json(201, { id: 92 })))
    await userEvent.selectOptions(await screen.findByLabelText('Head'), 'Test Courier')
    await userEvent.type(screen.getByLabelText('Expense amount'), '75.50')
    await userEvent.type(screen.getByLabelText('Note'), 'Sample parcel')
    await userEvent.click(screen.getByRole('button', { name: 'Add expense' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/expenses')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/expenses')[0]!.body).toEqual({ expense_head_id: 41, amount: '75.50', payment_mode_id: 1, note: 'Sample parcel' })
  })

  it('removes an expense with a reason and edits it with its version', async () => {
    const f = open(DAY, on('POST', '/billing/expenses/91/deactivate', () => json(200, { id: 91 })), on('PUT', '/billing/expenses/91', () => json(200, { id: 91 })))
    await userEvent.click(await screen.findByRole('button', { name: 'Remove expense Test Courier' }))
    const dialog = await screen.findByRole('dialog', { name: 'Remove expense' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    expect(await within(dialog).findByText('Enter the reason for removing the expense.')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Entered twice')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/expenses/91/deactivate')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/expenses/91/deactivate')[0]!.body).toEqual({ version: 1, reason: 'Entered twice' })
    await userEvent.click(await screen.findByRole('button', { name: 'Edit expense Test Courier' }))
    const edit = await screen.findByRole('dialog', { name: 'Edit expense' })
    const amount = within(edit).getByLabelText('Expense amount')
    await userEvent.clear(amount)
    await userEvent.type(amount, '60')
    await userEvent.click(within(edit).getByRole('button', { name: 'Save expense' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/billing/expenses/91')).toHaveLength(1))
    expect(callsTo(f, 'PUT', '/billing/expenses/91')[0]!.body).toMatchObject({ version: 1, amount: '60' })
  })

  it('closes the day with the counted cash as text', async () => {
    const f = open(DAY, on('POST', '/billing/day-close', () => json(201, { ...CLOSE })))
    await userEvent.type(await screen.findByLabelText('Cash counted'), '2850')
    await userEvent.click(screen.getByRole('button', { name: 'Close the day' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/day-close')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/day-close')[0]!.body).toEqual({ date: '2026-12-21', counted_cash: '2850' })
  })

  it('uses the server’s expected cash and difference when a reason is missing', async () => {
    open(DAY, on('POST', '/billing/day-close', () => failure(422, 'required', 'Enter the reason for the difference.', 'difference_reason', { expected_cash: '2850.00', difference: '-50.00' })))
    await userEvent.type(await screen.findByLabelText('Cash counted'), '2800')
    await userEvent.click(screen.getByRole('button', { name: 'Close the day' }))
    expect(await screen.findByText('Enter the reason for the difference.')).toBeInTheDocument()
    const note = screen.getByRole('group', { name: 'Difference' })
    expect(note).toHaveTextContent('₹ 2,850.00')
    expect(note).toHaveTextContent('-₹ 50.00')
  })

  it('asks for the opening cash where it is entered', async () => {
    const f = open({ ...DAY, opening_cash_entry: true, opening_source: 'entered' }, on('POST', '/billing/day-close', () => json(201, CLOSE)))
    await userEvent.type(await screen.findByLabelText('Opening cash'), '1000')
    await userEvent.type(screen.getByLabelText('Cash counted'), '2850')
    await userEvent.click(screen.getByRole('button', { name: 'Close the day' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/day-close')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/day-close')[0]!.body).toMatchObject({ opening_cash: '1000', counted_cash: '2850' })
  })

  it('a closed day shows its badge, Print and the earlier closes, takes no new expense, and reopens with a reason', async () => {
    const closed = {
      ...DAY, status: 'closed', close: CLOSE, can: { add_expense: false, edit_expenses: false, close: false, reopen: true },
      history: [{ ...CLOSE, id: 940, status: 'reopened', reopen_reason: 'Count redone', reopened_by: 'Test Admin', reopened_at: '2026-12-21T13:00:00Z' }],
    }
    const f = open(closed, on('POST', '/billing/day-close/951/reopen', () => json(200, { ...CLOSE, status: 'reopened' })))
    expect(await screen.findByText(/Closed by Test Reception/)).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Print the day close' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add expense' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Close the day' })).toBeNull()
    expect(screen.getByRole('region', { name: 'Earlier closes' })).toHaveTextContent('Count redone')
    await userEvent.click(screen.getByRole('button', { name: 'Reopen' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen the day' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen the day' }))
    expect(await within(dialog).findByText('Enter the reason for reopening.')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Count redone')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen the day' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/day-close/951/reopen')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/day-close/951/reopen')[0]!.body).toEqual({ version: 1, reason: 'Count redone' })
  })

  it('shows loading and error states', async () => {
    fakeFetch(at('GET', '/billing/day-close', never), ...withoutDay())
    const first = renderApp('/reception/day-close')
    expect(await screen.findByText('Loading the day…')).toBeInTheDocument()
    first.unmount()
    fakeFetch(at('GET', '/billing/day-close', () => failure(500, 'server_error', 'The server had a problem.')), ...withoutDay())
    renderApp('/reception/day-close')
    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
  })
})

describe('the OP slip offers the consultation bill', () => {
  const SLIP = {
    header: { name: 'Test Clinic', header_lines: [], address: null, phone: null, email: null, gstin: null, drug_licence_numbers: null },
    paper_size: 'A5', visit_id: 502, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36, gender: 'Female', mobile: null,
    visit_number: 'OP000013', visited_at: '2026-12-21T05:00:00Z', visit_date: '2026-12-21', visit_time: '10:30', doctor: 'Dr. Test Doctor', department: null,
    visit_type: 'Consultation', registration_fee_due: '200.00', registration_fee_note: null, consultation_fee_due: '500.00', consultation_fee_note: null,
  }
  function show(slip: unknown) {
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <AuthProvider>
          <MemoryRouter>
            <OpSlipDialog slip={slip as never} onClose={() => undefined} />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
  }

  it('creates the bill from the slip when charges are due and the user may bill', async () => {
    const f = fakeFetch(signedIn(['billing.create', 'billing.view']), on('POST', '/billing/bills/consultation', () => json(201, { ...BILL, created: true })))
    show(SLIP)
    await userEvent.click(await screen.findByRole('button', { name: 'Create consultation bill' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/bills/consultation')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/billing/bills/consultation')[0]!.body).toEqual({ visit_id: 502 })
  })

  it('offers no bill for a visit with nothing due', async () => {
    fakeFetch(signedIn(['billing.create']))
    show({ ...SLIP, registration_fee_due: '0.00', consultation_fee_due: '0.00' })
    expect(await screen.findByRole('button', { name: 'Print' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create consultation bill' })).toBeNull()
  })

  it('keeps the unbilled slip for a user without billing.create', async () => {
    fakeFetch(signedIn(['patients.view']))
    show(SLIP)
    expect(await screen.findByRole('button', { name: 'Print' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create consultation bill' })).toBeNull()
  })
})

describe('review corrections (F-11-T7 correction 1)', () => {
  const MANAGER = [VIEW, 'billing.print', 'billing.edit', 'billing.cancel', 'billing.refunds.approve', 'patients.view']
  const PATIENT = { id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', mobile: '+919000000001', is_active: true, version: 1, closed_into: null, closed_at: null, closed_records: [], documents: [] }

  it('F1: a manager (billing.edit, no billing.create) opens the edit of a procedure bill', async () => {
    fakeFetch(
      at('GET', '/billing/visits', () => json(200, VISITS)),
      at('GET', '/journeys/active', () => json(200, JOURNEYS)),
      at('GET', '/billing/bills/701', () => json(200, BILL)),
      ...common(MANAGER),
    )
    renderApp('/reception/billing/new?bill=701')
    expect(await screen.findByRole('heading', { name: 'Edit procedure bill' })).toBeInTheDocument()
  })

  it('F1: a user with neither right still gets not found on the form', async () => {
    fakeFetch(...common([VIEW]))
    renderApp('/reception/billing/new?visit=501')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })

  it('F2: a viewer without billing.collect sees the outstanding bills and the day lists but no payment form', async () => {
    fakeFetch(
      at('GET', '/patients/101', () => json(200, PATIENT)),
      at('GET', '/billing/outstanding', () => json(200, OUTSTANDING)),
      at('GET', '/billing/payments', () => json(200, { items: [], total: 0, page: 1, page_size: 20 })),
      ...common(MANAGER),
    )
    renderApp('/reception/payments?patient=101')
    expect(await screen.findByRole('table', { name: 'Outstanding bills' })).toHaveTextContent('TB1/PB/26-27/0001')
    expect(screen.getByText(/needs the right to take payments/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save payment' })).toBeNull()
    expect(screen.queryByRole('group', { name: 'Payment mode 1' })).toBeNull()
    expect(await screen.findByText('No payments today')).toBeInTheDocument()
  })

  it('F3: the procedure bill form finds a visit that is on page 2 of the day', async () => {
    const other = { ...VISITS.items[1]!, id: 900, visit_number: 'OP000900' }
    const f = fakeFetch(
      at('GET', '/billing/visits', (_init, url) =>
        url.includes('page=2') ? json(200, { ...VISITS, items: [VISITS.items[0]], total: 21, page: 2, page_size: 20 }) : json(200, { ...VISITS, items: [other], total: 21, page: 1, page_size: 20 }),
      ),
      at('GET', '/journeys/active', () => json(200, JOURNEYS)),
      ...common(),
    )
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    expect(await screen.findByRole('heading', { name: 'New procedure bill' })).toBeInTheDocument()
    expect(screen.getByText(/Test Patient One/)).toBeInTheDocument()
    expect(f.mock.calls.some(([u]) => String(u).includes('page=2'))).toBe(true)
  })
})

describe('verify repairs R3f, R6b, R6c and a day close row without a patient', () => {
  const MANAGER = [VIEW, 'billing.print', 'billing.edit', 'billing.cancel', 'billing.refunds.approve', 'patients.view']
  const PREVIEW = {
    bill_date: '2026-12-20', gross: '2000.00', discount: '0.00', taxable: '2000.00', cgst: '180.00', sgst: '180.00', igst: '0.00', cess: '0.00',
    net: '2360.00', round_off: '0.00', total: '2360.00', total_in_words: 'Rupees Two Thousand Three Hundred Sixty Only', lines: [BILL.lines[0]],
  }
  const formRoutes = (perms: string[], ...more: Route[]): Route[] => [
    ...more,
    at('GET', '/billing/visits', () => json(200, VISITS)),
    at('GET', '/journeys/active', () => json(200, JOURNEYS)),
    at('GET', '/billing/bills/701', () => json(200, BILL)),
    ...common(perms),
  ]

  it('R3f: the edit form previews through the bill own route, for a manager, and the new form keeps the old route', async () => {
    const f = fakeFetch(...formRoutes(MANAGER, at('POST', '/billing/bills/701/preview', () => json(200, PREVIEW))))
    renderApp('/reception/billing/new?bill=701')
    expect(await screen.findByRole('heading', { name: 'Edit procedure bill' })).toBeInTheDocument()
    const totals = await screen.findByRole('group', { name: 'Bill totals' })
    await waitFor(() => expect(totals).toHaveTextContent('₹ 2,360.00'))
    const sent = callsTo(f, 'POST', '/billing/bills/701/preview').at(-1)!.body
    expect(sent.visit_id).toBeUndefined()
    expect(sent.lines[0]).toMatchObject({ procedure_master_id: 61, quantity: '1' })
    expect(callsTo(f, 'POST', '/billing/bills/preview')).toHaveLength(0)
  })

  it('R10: totals of the lines before a change are never shown as the new ones: the form says it is working them out', async () => {
    let answer: (() => void) | undefined
    const second = new Promise<void>((resolve) => { answer = resolve })
    let calls = 0
    fakeFetch(...formRoutes(MANAGER, at('POST', '/billing/bills/701/preview', () => {
      calls += 1
      if (calls === 1) return json(200, PREVIEW)
      return second.then(() => json(200, { ...PREVIEW, total: '4720.00' })) as unknown as Response
    })))
    renderApp('/reception/billing/new?bill=701')
    const totals = await screen.findByRole('group', { name: 'Bill totals' }, { timeout: 5000 })
    expect(screen.queryByText('Working out the new totals…')).toBeNull()
    const quantity = within(screen.getByRole('group', { name: 'Line 1' })).getByLabelText('Quantity')
    await userEvent.clear(quantity)
    expect(await screen.findByText('Complete every line to see the new totals.')).toBeInTheDocument()
    await userEvent.type(quantity, '2')
    expect(await screen.findByText('Working out the new totals…')).toBeInTheDocument()
    answer!()
    await waitFor(() => expect(totals).toHaveTextContent('₹ 4,720.00'))
    expect(screen.queryByText('Working out the new totals…')).toBeNull()
  })

  it('R3f: the new bill form still previews through /billing/bills/preview', async () => {
    const f = fakeFetch(...formRoutes(ALL, at('POST', '/billing/bills/preview', () => json(200, PREVIEW))))
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    await screen.findByRole('heading', { name: 'New procedure bill' })
    const line = await screen.findByRole('group', { name: 'Line 1' })
    await userEvent.selectOptions(within(line).getByLabelText('Procedure'), 'Test Acne Peel')
    await waitFor(() => expect(callsTo(f, 'POST', '/billing/bills/preview').length).toBeGreaterThan(0))
    expect(callsTo(f, 'POST', '/billing/bills/preview').at(-1)!.body.visit_id).toBe(501)
  })

  it('R6c: a user with billing.edit only does not get the new-bill form for a visit', async () => {
    fakeFetch(...formRoutes(MANAGER))
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })

  it('R6c: a user with billing.create only does not get the edit form for a bill', async () => {
    fakeFetch(...formRoutes([VIEW, 'billing.create', 'billing.print']))
    renderApp('/reception/billing/new?bill=701')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })

  it('R6b: the payment form offers every outstanding bill of the patient, not only the first page', async () => {
    const PATIENT = { id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', mobile: '+919000000001', is_active: true, version: 1, closed_into: null, closed_at: null, closed_records: [], documents: [] }
    const [first, second] = OUTSTANDING.items
    const f = fakeFetch(
      at('GET', '/patients/101', () => json(200, PATIENT)),
      at('GET', '/billing/outstanding', (_init, url) =>
        url.includes('page=2')
          ? json(200, { ...OUTSTANDING, items: [second], total: 2, page: 2, page_size: 1 })
          : json(200, { ...OUTSTANDING, items: [first], total: 2, page: 1, page_size: 1 }),
      ),
      at('GET', '/billing/payments', () => json(200, { items: [], total: 0, page: 1, page_size: 20 })),
      ...common(),
    )
    renderApp('/reception/payments?patient=101')
    const bills = await screen.findByRole('table', { name: 'Bills to settle' })
    expect(within(bills).getByLabelText('Apply to TB1/PB/26-27/0001')).toBeInTheDocument()
    expect(within(bills).getByLabelText('Apply to TB1/CB/26-27/0002')).toBeInTheDocument()
    expect(f.mock.calls.some(([u]) => String(u).includes('page=2'))).toBe(true)
  })

  it('a day close transaction of a patient the user may not see shows its number, mode and amount without a name', async () => {
    const day = { ...DAY, transactions: [{ ...DAY.transactions[0]!, patient: null }] }
    fakeFetch(at('GET', '/billing/day-close', () => json(200, day)), ...withoutDay())
    renderApp('/reception/day-close')
    const row = await screen.findByRole('row', { name: /TB1\/RC\/26-27\/0001/ })
    expect(row).toHaveTextContent('Cash')
    expect(row).toHaveTextContent('₹ 2,000.00')
  })
})

describe('verify repair R8: start a journey from the procedure bill form', () => {
  const JOURNEY_OPTIONS = {
    branch_id: 11, enabled: true, today: '2026-12-21', categories: [{ id: 1, name: 'Test Skin', default_sessions: null }],
    treatments: [{ id: 41, name: 'Test Acne Peel', treatment_category_id: 1, default_sessions: 6 }], doctors: [{ id: 21, name: 'Dr. Test Doctor' }],
    statuses: [], require_treatment: false, max_future_start_days: 30, can: {}, doctor_id: 21,
  }
  const NEW_JOURNEY = { id: 302, label: 'Test Acne Peel', doctor: 'Dr. Test Doctor', start_date: '2026-12-21', branch_id: 11 }
  const PREVIEW = {
    bill_date: '2026-12-21', gross: '2000.00', discount: '0.00', taxable: '2000.00', cgst: '180.00', sgst: '180.00', igst: '0.00', cess: '0.00',
    net: '2360.00', round_off: '0.00', total: '2360.00', total_in_words: 'Rupees Two Thousand Three Hundred Sixty Only', lines: [BILL.lines[0]],
  }
  const WITH = [...ALL, 'journeys.create']
  const setup = (perms: string[], options = OPTIONS, extra: Route[] = []) => {
    let started = false
    const f = fakeFetch(
      ...extra,
      at('POST', '/journeys', () => {
        started = true
        return json(201, { journey: { id: 302 } })
      }),
      at('GET', '/journeys/options', () => json(200, JOURNEY_OPTIONS)),
      at('GET', '/journeys/active', () => json(200, { items: started ? [...JOURNEYS.items, NEW_JOURNEY] : JOURNEYS.items })),
      at('POST', '/billing/bills/preview', () => json(200, PREVIEW)),
      at('POST', '/billing/bills/701/preview', () => json(200, PREVIEW)),
      at('GET', '/billing/visits', () => json(200, VISITS)),
      at('GET', '/billing/bills/701', () => json(200, BILL)),
      signedIn(perms),
      at('GET', '/billing/options', () => json(200, options)),
      ...common(perms).slice(2),
    )
    return f
  }
  const startFromForm = async () => {
    await userEvent.click(await screen.findByRole('button', { name: 'Start a journey' }))
    const dialog = await screen.findByRole('dialog', { name: 'Start journey' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Category/), 'Test Skin')
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Treatment/), 'Test Acne Peel')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start journey' }))
  }

  it('offers Start a journey to a user with journeys.create, puts the new journey on the lines without one and keeps what was typed', async () => {
    const f = setup(WITH)
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    await screen.findByRole('heading', { name: 'New procedure bill' })
    const line = await screen.findByRole('group', { name: 'Line 1' })
    await userEvent.selectOptions(within(line).getByLabelText('Procedure'), 'Test Acne Peel')
    await userEvent.type(within(line).getByLabelText('Comment'), 'kept text')
    await startFromForm()
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys')[0]!.body).toMatchObject({ patient_id: 101, treatment_category_id: 1, treatment_id: 41, doctor_id: 21 })
    await waitFor(() => expect(within(screen.getByRole('group', { name: 'Line 1' })).getByLabelText('Journey')).toHaveValue('302'))
    expect(within(screen.getByRole('group', { name: 'Line 1' })).getByLabelText('Procedure')).toHaveValue('61')
    expect(within(screen.getByRole('group', { name: 'Line 1' })).getByLabelText('Comment')).toHaveValue('kept text')
  })

  it('R11: says so when the journey form cannot load, instead of doing nothing', async () => {
    setup(WITH, OPTIONS, [at('GET', '/journeys/options', () => failure(500, 'server_error', 'Something went wrong.'))])
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    await userEvent.click(await screen.findByRole('button', { name: 'Start a journey' }))
    expect(await screen.findByText(/The journey form could not be loaded/)).toBeInTheDocument()
  })

  it('R11: a refusal on the line goes once the new journey fills it', async () => {
    setup(WITH, OPTIONS, [at('POST', '/billing/bills/procedure', () => failure(422, 'journey_required', 'Choose the journey.', 'lines.0.journey_id'))])
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    const line = await screen.findByRole('group', { name: 'Line 1' })
    await userEvent.selectOptions(within(line).getByLabelText('Procedure'), 'Test Acne Peel')
    await userEvent.click(screen.getByRole('button', { name: /^Save$/ }))
    expect(await within(line).findByText('Choose the journey.')).toBeInTheDocument()
    await startFromForm()
    await waitFor(() => expect(within(screen.getByRole('group', { name: 'Line 1' })).getByLabelText('Journey')).toHaveValue('302'))
    expect(within(screen.getByRole('group', { name: 'Line 1' })).queryByText('Choose the journey.')).toBeNull()
  })

  it('leaves a line that already has a journey as it is', async () => {
    setup(WITH)
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    await screen.findByRole('heading', { name: 'New procedure bill' })
    await userEvent.click(await screen.findByRole('button', { name: 'Add line' }))
    const first = await screen.findByRole('group', { name: 'Line 1' })
    await userEvent.selectOptions(await within(first).findByLabelText('Journey'), '301')
    await startFromForm()
    await waitFor(() => expect(within(screen.getByRole('group', { name: 'Line 2' })).getByLabelText('Journey')).toHaveValue('302'))
    expect(within(screen.getByRole('group', { name: 'Line 1' })).getByLabelText('Journey')).toHaveValue('301')
  })

  it('is on the edit form too', async () => {
    setup(WITH)
    renderApp('/reception/billing/new?bill=701')
    expect(await screen.findByRole('heading', { name: 'Edit procedure bill' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Start a journey' })).toBeInTheDocument()
  })

  it('shows no action without journeys.create, and keeps the hint', async () => {
    fakeFetch(
      at('GET', '/journeys/active', () => json(200, { items: [] })),
      at('GET', '/billing/visits', () => json(200, VISITS)),
      ...common(),
    )
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    await screen.findByRole('heading', { name: 'New procedure bill' })
    expect(await screen.findByText(/no active treatment journey/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Start a journey' })).toBeNull()
  })

  it('shows nothing about journeys when they are switched off', async () => {
    setup(WITH, { ...OPTIONS, journeys_enabled: false })
    renderApp('/reception/billing/new?visit=501&date=2026-12-21')
    await screen.findByRole('heading', { name: 'New procedure bill' })
    await screen.findByRole('group', { name: 'Line 1' })
    expect(screen.queryByRole('button', { name: 'Start a journey' })).toBeNull()
    expect(screen.queryByLabelText('Journey')).toBeNull()
  })
})
