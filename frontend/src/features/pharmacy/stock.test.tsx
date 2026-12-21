import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from '../../test/renderApp'
import {
  ADJUSTMENTS, at, BATCH_DETAIL, callsTo, choose, DEAD, EXPIRY, failure, fakeFetch, json, MANAGER, never, on, OPTIONS, PHARMACIST, REORDER, signedIn, STOCK, type Route,
} from './pharmacyTestData'

// F-14-T6 (Master PRD F-14-T06; PRD #86 req. 3, 4, 8, 13; AC-PHA-02; tech spec #86 §Screens, §Testing T6): Pharmacy › Stock:
// stock by item and batch, the expiry, reorder and dead-stock lists, the adjustments and the adjust dialog. Invented data only.

function api(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/pharmacy/options', () => json(200, OPTIONS)),
    at('GET', '/pharmacy/stock', () => json(200, STOCK)),
    at('GET', '/pharmacy/stock/expiry', () => json(200, EXPIRY)),
    at('GET', '/pharmacy/stock/reorder', () => json(200, REORDER)),
    at('GET', '/pharmacy/stock/dead', () => json(200, DEAD)),
    at('GET', '/pharmacy/stock/batches/41', () => json(200, BATCH_DETAIL)),
    at('GET', '/pharmacy/adjustments', () => json(200, ADJUSTMENTS)),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

const rowOf = (table: HTMLElement, text: RegExp | string) => within(table).getByRole('row', { name: text })

describe('Pharmacy › Stock: the stock tab', () => {
  it('shows each item with its available quantity, reorder level and status, and its batches', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock')
    const table = await screen.findByRole('table', { name: 'Stock by item' })
    const cream = rowOf(table, /Test Calm Cream/)
    expect(within(cream).getByText('IT00001', { exact: false })).toBeInTheDocument()
    expect(within(cream).getByText('43')).toBeInTheDocument()
    expect(within(cream).getByText('50')).toBeInTheDocument()
    expect(within(cream).getByText('Low')).toBeInTheDocument()
    expect(within(rowOf(table, /Test Exam Gloves/)).getByText('OK')).toBeInTheDocument()
    expect(within(rowOf(table, /Test Exam Gloves/)).getByText('Not for sale')).toBeInTheDocument()
    // Batches of the item, with the expiry marks (AC-PHA-02: an expired batch is marked).
    const batches = screen.getAllByRole('table', { name: 'Batches of Test Calm Cream' })[0]!
    expect(within(rowOf(batches, /OLD9/)).getByText('Expired')).toBeInTheDocument()
    expect(within(rowOf(batches, /B300/)).getByText('Near expiry')).toBeInTheDocument()
    expect(within(rowOf(batches, /B100/)).queryByText('Expired')).not.toBeInTheDocument()
    expect(within(rowOf(batches, /B100/)).getByText('₹55.00')).toBeInTheDocument()
  })

  it('asks the server for a kind, a search text and nothing when empty', async () => {
    const fetch = api(PHARMACIST)
    renderApp('/pharmacy/stock')
    await screen.findByRole('table', { name: 'Stock by item' })
    await userEvent.click(screen.getByRole('button', { name: 'Consumables' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('/pharmacy/stock?') && String(u).includes('kind=consumable'))).toBe(true))
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search item or code' }), 'cream')
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('q=cream'))).toBe(true))
  })

  it('shows loading, empty and error states', async () => {
    api(PHARMACIST, at('GET', '/pharmacy/stock', () => never()))
    const view = renderApp('/pharmacy/stock')
    expect(await screen.findByText('Loading the stock…')).toBeInTheDocument()
    view.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/stock', () => json(200, { ...STOCK, items: [], total: 0 })))
    const empty = renderApp('/pharmacy/stock')
    expect(await screen.findByText('No stock here')).toBeInTheDocument()
    empty.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/stock', () => failure(500, 'server_error', 'The stock failed.')))
    renderApp('/pharmacy/stock')
    expect(await screen.findByText('The stock could not be loaded')).toBeInTheDocument()
    expect(screen.getByText('The stock failed.')).toBeInTheDocument()
  })

  it('shows the batch history: its movements', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock')
    const batches = (await screen.findAllByRole('table', { name: 'Batches of Test Calm Cream' }))[0]!
    await userEvent.click(within(rowOf(batches, /B100/)).getByRole('button', { name: 'History of batch B100' }))
    const dialog = await screen.findByRole('dialog', { name: 'Test Calm Cream · batch B100' })
    const moves = await within(dialog).findByRole('table', { name: 'Movements' })
    expect(within(moves).getByText('Purchase')).toBeInTheDocument()
    expect(within(moves).getByText('Adjustment')).toBeInTheDocument()
    expect(within(moves).getByText('+40')).toBeInTheDocument()
    expect(within(moves).getByText('-1')).toBeInTheDocument()
  })

  it('does not offer Adjust without the adjust right', async () => {
    api(MANAGER)
    renderApp('/pharmacy/stock')
    const batches = (await screen.findAllByRole('table', { name: 'Batches of Test Calm Cream' }))[0]!
    expect(within(batches).queryByRole('button', { name: /Adjust batch/ })).not.toBeInTheDocument()
    expect(within(batches).getByRole('button', { name: 'History of batch B100' })).toBeInTheDocument()
  })
})

async function openAdjust(batch = 'B100') {
  const batches = (await screen.findAllByRole('table', { name: 'Batches of Test Calm Cream' }))[0]!
  await userEvent.click(within(rowOf(batches, new RegExp(batch))).getByRole('button', { name: `Adjust batch ${batch}` }))
  return screen.findByRole('dialog', { name: `Adjust stock · Test Calm Cream · batch ${batch}` })
}

describe('Pharmacy › Stock: adjusting a batch', () => {
  it('offers only the reasons that allow the direction, and sends the count the user saw', async () => {
    const result = { id: 5, batch_id: 41, reason_id: 1, direction: 'out', quantity: '-2.000', quantity_after: '35.000', note: 'Opened box', movement_id: 9, batch_version: 5 }
    const fetch = api(PHARMACIST, on('POST', '/pharmacy/adjustments', () => json(201, result)))
    renderApp('/pharmacy/stock')
    const dialog = await openAdjust()
    expect(within(dialog).getByText(/On hand: 37/)).toBeInTheDocument()
    const reason = within(dialog).getByLabelText(/^Reason/)
    await within(reason).findByRole('option', { name: 'Test used in clinic' }) // the reasons have loaded
    // Removing: reasons for out and for both; adding: reasons for in and for both.
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Direction/), 'out')
    expect(within(reason).getAllByRole('option').map((o) => o.textContent)).toEqual(['Choose…', 'Test used in clinic', 'Test count correction'])
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Direction/), 'in')
    expect(within(reason).getAllByRole('option').map((o) => o.textContent)).toEqual(['Choose…', 'Test found in count', 'Test count correction'])
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Direction/), 'out')
    await userEvent.type(within(dialog).getByLabelText(/^Quantity/), '2')
    await choose(reason, 'Test used in clinic')
    await userEvent.type(within(dialog).getByLabelText('Note'), 'Opened box')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save adjustment' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/pharmacy/adjustments')).toHaveLength(1))
    const call = callsTo(fetch, 'POST', '/pharmacy/adjustments')[0]
    expect(call?.body).toEqual({ batch_id: 41, direction: 'out', quantity: '2', reason_id: 1, note: 'Opened box', version: 4 })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/Stock adjusted: 35 on hand/)).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('asks for the quantity and the reason', async () => {
    const fetch = api(PHARMACIST)
    renderApp('/pharmacy/stock')
    const dialog = await openAdjust()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save adjustment' }))
    expect(await within(dialog).findByText('Enter the quantity')).toBeInTheDocument()
    expect(within(dialog).getByText('Choose the reason')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/pharmacy/adjustments')).toHaveLength(0)
  })

  it('shows a removal larger than on hand on the quantity field', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/adjustments', () => failure(409, 'stock_insufficient', 'Only 37 are on hand.', 'quantity')))
    renderApp('/pharmacy/stock')
    const dialog = await openAdjust()
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Direction/), 'out')
    await userEvent.type(within(dialog).getByLabelText(/^Quantity/), '90')
    await choose(within(dialog).getByLabelText(/^Reason/), 'Test used in clinic')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save adjustment' }))
    await waitFor(() => expect(within(dialog).getByLabelText(/^Quantity/)).toHaveAccessibleDescription('Only 37 are on hand.'))
  })

  it('tells the user when the count changed since they looked', async () => {
    api(PHARMACIST, on('POST', '/pharmacy/adjustments', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload and try again.')))
    renderApp('/pharmacy/stock')
    const dialog = await openAdjust()
    await userEvent.type(within(dialog).getByLabelText(/^Quantity/), '1')
    await choose(within(dialog).getByLabelText(/^Reason/), 'Test count correction')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save adjustment' }))
    expect(await within(dialog).findByText('This record was changed by someone else. Reload and try again.')).toBeInTheDocument()
  })

  it('lets an expired batch be cleared by an adjustment', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock')
    const dialog = await openAdjust('OLD9')
    expect(within(dialog).getByText(/This batch has expired/)).toBeInTheDocument()
  })
})

describe('Pharmacy › Stock: the other tabs', () => {
  it('moves between the tabs by their addresses', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock')
    await screen.findByRole('table', { name: 'Stock by item' })
    const tabs = screen.getByRole('navigation', { name: 'Stock views' })
    expect(within(tabs).getByRole('link', { name: 'Stock' })).toHaveAttribute('aria-current', 'page')
    await userEvent.click(within(tabs).getByRole('link', { name: 'Expiry' }))
    expect(await screen.findByRole('table', { name: 'Expiry list' })).toBeInTheDocument()
    expect(within(tabs).getByRole('link', { name: 'Expiry' })).toHaveAttribute('aria-current', 'page')
  })

  it('lists expired and near-expiry batches and changes the window for the view only', async () => {
    const fetch = api(PHARMACIST)
    renderApp('/pharmacy/stock/expiry')
    const table = await screen.findByRole('table', { name: 'Expiry list' })
    const old = rowOf(table, /OLD9/)
    expect(within(old).getByText('Expired')).toBeInTheDocument()
    expect(within(old).getByText('₹84.00')).toBeInTheDocument()
    expect(within(rowOf(table, /B300/)).getByText('Near expiry')).toBeInTheDocument()
    expect(within(rowOf(table, /B300/)).getByText('30 days')).toBeInTheDocument()
    const days = screen.getByLabelText('Days ahead')
    expect(days).toHaveValue(90)
    await userEvent.clear(days)
    await userEvent.type(days, '45')
    await waitFor(() => expect(callsTo(fetch, 'GET', '/pharmacy/stock/expiry?days=45').length).toBeGreaterThan(0))
  })

  it('lists the items to reorder and how many have no level', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock/reorder')
    const table = await screen.findByRole('table', { name: 'Reorder list' })
    const row = rowOf(table, /Test Calm Cream/)
    expect(within(row).getByText('43')).toBeInTheDocument()
    expect(within(row).getByText('50')).toBeInTheDocument()
    expect(screen.getByText(/3 active items have no reorder level/)).toBeInTheDocument()
  })

  it('lists dead stock with its value', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock/dead')
    const table = await screen.findByRole('table', { name: 'Dead stock' })
    const row = rowOf(table, /Test Exam Gloves/)
    expect(within(row).getByText('01 Aug 2026')).toBeInTheDocument()
    expect(screen.getByText(/No outward movement for 90 days/)).toBeInTheDocument()
    expect(screen.getAllByText('₹250.00').length).toBeGreaterThan(0)
  })

  it('lists the adjustments with their reason, note and who made them', async () => {
    api(PHARMACIST)
    renderApp('/pharmacy/stock/adjustments')
    const table = await screen.findByRole('table', { name: 'Adjustments' })
    const row = rowOf(table, /Test Calm Cream/)
    expect(within(row).getByText('Test count correction')).toBeInTheDocument()
    expect(within(row).getByText('Test note')).toBeInTheDocument()
    expect(within(row).getByText('Test Admin')).toBeInTheDocument()
    expect(within(row).getByText('-1')).toBeInTheDocument()
  })

  it('shows empty and error states on a list tab', async () => {
    api(PHARMACIST, at('GET', '/pharmacy/stock/reorder', () => json(200, { today: '2026-12-21', items: [], without_level: 0 })))
    const view = renderApp('/pharmacy/stock/reorder')
    expect(await screen.findByText('Nothing to reorder')).toBeInTheDocument()
    view.unmount()
    vi.unstubAllGlobals()
    api(PHARMACIST, at('GET', '/pharmacy/stock/dead', () => failure(500, 'server_error', 'The dead stock failed.')))
    renderApp('/pharmacy/stock/dead')
    expect(await screen.findByText('The dead-stock list could not be loaded')).toBeInTheDocument()
  })
})
