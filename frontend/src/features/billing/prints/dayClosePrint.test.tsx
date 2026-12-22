import { render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch, json, ME, on, token, type Route as FakeRoute } from '../../../test/fakeApi'
import { renderApp } from '../../../test/renderApp'
import { DayClosePrint } from './DayClosePrint'
import type { DayClosePrint as DayCloseData } from './printsApi'

// F-11-T6 (Master PRD F-11-T06 part; PRD #95 req. 17, 18; §10.1.7): the day close shows its blocks in print order
// from the server's stored figures, A4 or A5, with DUPLICATE on a later copy and REOPENED with its reason on a close
// that was reopened; nothing is added up in the browser. Invented data only.

const close: DayCloseData = {
  kind: 'day_close',
  title: 'DAY CLOSE',
  document_id: 9,
  copy_number: 1,
  duplicate: false,
  header: { name: 'Test Clinic Trivandrum', header_lines: ['Skin and hair care'], address: '1 Test Road', phone: '0000 000000', email: null, gstin: '00TESTGSTIN00Z0', drug_licence_numbers: null, logo_url: null, logo_expires_in: null },
  clinic_type: null,
  paper_size: 'A4',
  marks: { duplicate: false, cancelled: null, edited_on: null, reopened: null },
  day: { date: '2026-12-21', status: 'closed' },
  opening_cash: '1000.00',
  opening_source: 'entered',
  collections: [
    { mode: 'Cash', amount: '500.30' },
    { mode: 'Test Card', amount: '300.00' },
  ],
  collected: '800.30',
  refunds: [{ mode: 'Cash', amount: '100.05' }],
  refunded: '100.05',
  expenses_by_head: [
    { head: 'Test Courier', amount: '25.00' },
    { head: 'Test Tea', amount: '50.00' },
  ],
  expenses_by_mode: [
    { mode: 'Cash', amount: '50.00' },
    { mode: 'Test Card', amount: '25.00' },
  ],
  expenses: '75.00',
  expected_cash: '1350.25',
  counted_cash: '1350.00',
  difference: '-0.25',
  difference_reason: 'Test coin lost',
  closed_by: { name: 'Test Desk', date: '2026-12-21', time: '19:15' },
  footer: { declaration: null, terms: null, computer_generated: 'This is a computer-generated document.' },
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

describe('Day close print (§10.1.7)', () => {
  it('shows the opening cash, collections, refunds, expenses, closing cash and the difference in print order', () => {
    render(<DayClosePrint data={close} />)
    const sheet = screen.getByRole('article', { name: 'Day close' })
    expect(sheet).toHaveAttribute('data-paper', 'A4')
    inOrder(sheet, [
      'Test Clinic Trivandrum', 'DAY CLOSE', 'Day', 'Date', '21 Dec 2026',
      'Opening cash', 'Entered', '₹\u00a01,000.00',
      'Collections by mode', 'Cash', '₹\u00a0500.30', 'Test Card', '₹\u00a0300.00', 'Total collected', '₹\u00a0800.30',
      'Refunds', 'Cash', '₹\u00a0100.05', 'Total refunded', '₹\u00a0100.05',
      'Expenses', 'Test Courier', '₹\u00a025.00', 'Test Tea', '₹\u00a050.00', 'Total expenses', '₹\u00a075.00',
      'Paid by Cash', '₹\u00a050.00', 'Paid by Test Card', '₹\u00a025.00',
      'Closing cash', 'Expected cash', '₹\u00a01,350.25', 'Counted cash', '₹\u00a01,350.00',
      'Difference', '-₹\u00a00.25', 'Reason', 'Test coin lost',
      'Closed by', 'Test Desk', 'This is a computer-generated document.',
    ])
    expect(within(sheet).queryByRole('note')).not.toBeInTheDocument()
  })

  it('keeps every total on a day with no money, says the opening cash was carried, and prints A5', () => {
    render(<DayClosePrint data={{ ...close, paper_size: 'A5', opening_source: 'carried', collections: [], refunds: [], expenses_by_head: [], expenses_by_mode: [], collected: '0.00', refunded: '0.00', expenses: '0.00', difference: '0.00', difference_reason: null }} />)
    const sheet = screen.getByRole('article', { name: 'Day close' })
    expect(sheet).toHaveAttribute('data-paper', 'A5')
    inOrder(sheet, ['Opening cash', 'Carried from the previous close', 'Collections by mode', 'Total collected', '₹\u00a00.00', 'Difference', '₹\u00a00.00'])
    expect(within(sheet).queryByText('Reason')).not.toBeInTheDocument()
  })

  it('stamps REOPENED with its reason and day, and DUPLICATE on a later copy', () => {
    render(<DayClosePrint data={{ ...close, day: { ...close.day, status: 'reopened' }, copy_number: 2, duplicate: true, marks: { duplicate: true, cancelled: null, edited_on: null, reopened: { reason: 'Test late payment', date: '2026-12-22' } } }} />)
    expect(screen.getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
    const mark = screen.getByRole('note', { name: 'REOPENED' })
    expect(mark).toHaveTextContent('Test late payment')
    expect(mark).toHaveTextContent('22 Dec 2026')
  })
})

const signedIn = (permissions: string[]): FakeRoute => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))

describe('The print page opens the day close', () => {
  beforeEach(() => {
    vi.spyOn(window, 'print').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('a day close opened by its address records a copy and shows the close', async () => {
    fakeFetch(signedIn(['billing.print']), on('POST', '/billing/prints', () => json(200, close)))
    renderApp('/reception/billing/print/day_close/9')
    expect(await screen.findByRole('article', { name: 'Day close' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Day close' })).toBeInTheDocument()
  })
})
