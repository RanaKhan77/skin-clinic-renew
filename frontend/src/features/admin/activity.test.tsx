import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-21-T02: Admin › Activity history (REQ-AUD-002, AC-NTF-02, §10.2.4; issue #29 decision AC3,
// AC4, AC5). Invented data only.

const OPTIONS = {
  types: [
    { code: 'update', label: 'Changed' },
    { code: 'insert', label: 'Created' },
    { code: 'user_type_changed', label: 'User type changed' },
  ],
  users: [
    { id: 1, full_name: 'Test Admin' },
    { id: 5, full_name: 'Desk Person' },
  ],
  branches: [
    { id: 11, code: 'TB1', name: 'Test Branch One' },
    { id: 12, code: 'TB2', name: 'Test Branch Two' },
  ],
  tables: [
    { code: 'branch', label: 'Branch' },
    { code: 'app_user', label: 'User' },
  ],
}
const row = (over: Record<string, unknown>) => ({
  id: 0, occurred_at: '2026-12-16T04:30:00Z', user_id: 1, user_name: 'Test Admin', branch_id: 11, branch_code: 'TB1',
  branch_name: 'Test Branch One', action: 'update', type_label: 'Changed', table_name: 'branch', table_label: 'Branch',
  record_id: '11', record_label: 'Branch #11', description: 'Changed Branch #11', reason: null, before: null, after: null,
  ...over,
})
const ROWS = [
  row({ id: 41, before: { name: 'Old Invented Name' }, after: { name: 'New Invented Name' } }),
  row({ id: 40, action: 'sign_in', type_label: 'Signed in', table_name: 'app_user', table_label: 'User', record_id: '1',
    record_label: 'User #1', description: 'Signed in', branch_id: null, branch_code: null, branch_name: null, reason: 'Invented reason' }),
]
const page = (items = ROWS, total = items.length, pageNo = 1) => ({ items, total, page: pageNo, page_size: 50 })

const signedIn = (permissions = ['audit.view']): Route =>
  on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
/** Every search call, with its query string. */
const searchRoute = (answer: (params: URLSearchParams) => Response): Route => (url, init) => {
  if ((init.method ?? 'GET') !== 'GET') return undefined
  const [path, query = ''] = url.split('?')
  return path === '/api/v1/admin/activity' ? answer(new URLSearchParams(query)) : undefined
}

function activityApi(...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(),
    on('GET', '/notifications/unread-count', () => json(200, { unread: 0, poll_seconds: 60 })),
    on('GET', '/admin/activity/options', () => json(200, OPTIONS)),
    searchRoute(() => json(200, page())),
  )
}

const searches = (fetch: ReturnType<typeof fakeFetch>) =>
  fetch.mock.calls
    .map(([u]) => String(u))
    .filter((u) => u.split('?')[0] === '/api/v1/admin/activity')
    .map((u) => new URLSearchParams(u.split('?')[1] ?? ''))

const table = () => screen.findByRole('table', { name: 'Activity' })

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('Setup › Activity history', () => {
  it('is in the menu for a user with audit.view', async () => {
    activityApi()
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Activity history' })).toHaveAttribute('href', '/admin/activity')
  })

  it('shows "not found" to a user without the permission', async () => {
    fakeFetch(signedIn(['admin.users.view']), on('GET', '/notifications/unread-count', () => json(200, { unread: 0, poll_seconds: 60 })))
    renderApp('/admin/activity')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Activity history' })).not.toBeInTheDocument()
  })

  it('shows loading, then user, time, branch, record, description and reason, read-only', async () => {
    let release: () => void = () => undefined
    const gate = new Promise<void>((done) => (release = done))
    activityApi(searchRoute(() => gate.then(() => json(200, page())) as unknown as Response))
    renderApp('/admin/activity')
    expect(await screen.findByRole('heading', { name: 'Activity history' })).toBeInTheDocument()
    expect(await screen.findByText('Loading activity…')).toBeInTheDocument()
    release()
    const list = await table()
    const first = within(list).getByText('Changed Branch #11').closest('tr') as HTMLElement
    expect(within(first).getByText('Test Admin')).toBeInTheDocument()
    expect(within(first).getByText('TB1')).toBeInTheDocument()
    expect(within(first).getByText('Branch #11')).toBeInTheDocument()
    expect(within(first).getByText('Changed')).toBeInTheDocument()
    const second = within(list).getByText('Invented reason').closest('tr') as HTMLElement
    // A row with no branch (a sign-in) says so; it is not a row of every branch.
    expect(within(second).getByText('No branch')).toBeInTheDocument()
    expect(within(second).queryByText('All branches')).not.toBeInTheDocument()
    // Read-only: no edit or delete anywhere on the screen (BR-NTF-060).
    expect(screen.queryByRole('button', { name: /edit|delete|remove/i })).not.toBeInTheDocument()
  })

  it('shows the before and after values of a change', async () => {
    activityApi()
    renderApp('/admin/activity')
    const list = await table()
    const toggle = within(list).getByRole('button', { name: 'Show values: Changed Branch #11' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const values = await screen.findByRole('table', { name: 'Values before and after: Changed Branch #11' })
    const name = within(values).getByText('name').closest('tr') as HTMLElement
    expect(within(name).getByText('Old Invented Name')).toBeInTheDocument()
    expect(within(name).getByText('New Invented Name')).toBeInTheDocument()
  })

  it('searches by date range, type, user, record and branch together', async () => {
    const fetch = activityApi()
    renderApp('/admin/activity')
    await table()
    // The top bar has its own Branch picker: the filters are found inside the search form.
    const form = within(screen.getByRole('form', { name: 'Search the activity' }))
    await userEvent.type(form.getByLabelText('From'), '2026-12-01')
    await userEvent.type(form.getByLabelText('To'), '2026-12-16')
    await userEvent.selectOptions(form.getByLabelText('Activity type'), 'update')
    await userEvent.selectOptions(form.getByLabelText('User'), '1')
    await userEvent.selectOptions(form.getByLabelText('Record type'), 'branch')
    await userEvent.type(form.getByLabelText('Record number'), '11')
    await userEvent.selectOptions(form.getByLabelText('Branch'), '11')
    await userEvent.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => {
      const last = searches(fetch).at(-1)!
      expect(Object.fromEntries(last)).toMatchObject({
        date_from: '2026-12-01', date_to: '2026-12-16', type: 'update', user_id: '1', table: 'branch',
        record_id: '11', branch_id: '11', page: '1',
      })
    })
    await userEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect([...searches(fetch).at(-1)!.keys()]).toEqual(['page']))
  })

  it('shows an empty state', async () => {
    activityApi(searchRoute(() => json(200, page([]))))
    renderApp('/admin/activity')
    expect(await screen.findByText('No matching activity')).toBeInTheDocument()
  })

  it('shows an error state with a retry', async () => {
    activityApi(searchRoute(() => json(500, { error: { code: 'boom', message: 'Server problem.' } })))
    renderApp('/admin/activity')
    const alert = await screen.findByText('This could not be loaded')
    expect(alert.closest('[role="alert"]')).toHaveTextContent('Server problem.')
    expect(within(alert.closest('[role="alert"]') as HTMLElement).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('pages through the results', async () => {
    const fetch = activityApi(
      searchRoute((p) => json(200, page(p.get('page') === '2' ? [row({ id: 7, description: 'Invented page two' })] : ROWS, 51, Number(p.get('page'))))),
    )
    renderApp('/admin/activity')
    await table()
    expect(screen.getByText('Page 1 of 2 · 51 entries')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByText('Invented page two')).toBeInTheDocument()
    expect(searches(fetch).at(-1)!.get('page')).toBe('2')
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
  })
})
