import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-21-T01: Top bar › Bell (REQ-NTF-001; issue #29 decision AC1, AC2, AC5). Invented data only.

const note = (over: Record<string, unknown>) => ({
  id: 0, kind: 'approval_waiting', kind_label: 'Approval waiting', title: '', branch_id: 11,
  record_table: null, record_id: null, link: null, created_at: '2026-12-16T04:30:00Z', read_at: null, is_read: false,
  ...over,
})
const NOTES = [
  note({ id: 1, title: 'Invented approval waits', link: '/admin/users' }),
  note({ id: 2, title: 'Invented stock runs low', kind: 'low_stock', kind_label: 'Low stock' }),
  note({ id: 3, title: 'Invented earlier note', read_at: '2026-12-15T04:30:00Z', is_read: true }),
]
const page = (items = NOTES, unread = 2) => ({ items, total: items.length, unread, page: 1, page_size: 20 })

const signedIn: Route = on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions: ['admin.users.view'] })))
const listRoute = (answer: () => Response): Route => (url, init) =>
  url.startsWith('/api/v1/notifications?') && (init.method ?? 'GET') === 'GET' ? answer() : undefined

function bellApi(...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn,
    on('GET', '/notifications/unread-count', () => json(200, { unread: 2, poll_seconds: 60, enabled: true })),
    listRoute(() => json(200, page())),
    on('GET', '/admin/users', () => json(200, [])),
    on('GET', '/admin/roles', () => json(200, [])),
    on('GET', '/admin/permissions', () => json(200, [])),
    on('GET', '/admin/licence-status', () => json(500, { error: { code: 'x', message: 'x' } })),
  )
}

const bell = () => screen.findByRole('button', { name: /^Notifications/ })

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('Top bar › Bell', () => {
  it('shows the unread count on the bell', async () => {
    bellApi()
    renderApp('/')
    const button = await bell()
    await waitFor(() => expect(button).toHaveAccessibleName('Notifications, 2 unread'))
    expect(within(button).getByText('2')).toBeInTheDocument()
    expect(button).toHaveAttribute('aria-expanded', 'false')
  })

  it('shows no count when nothing is unread', async () => {
    bellApi(on('GET', '/notifications/unread-count', () => json(200, { unread: 0, poll_seconds: 60, enabled: true })))
    renderApp('/')
    const button = await bell()
    await waitFor(() => expect(button).toHaveAccessibleName('Notifications, 0 unread'))
    expect(within(button).queryByText('0')).not.toBeInTheDocument()
  })

  it('opens the list with unread ones marked, and closes with Escape back to the bell', async () => {
    bellApi()
    renderApp('/')
    await userEvent.click(await bell())
    const panel = await screen.findByRole('region', { name: 'Notifications' })
    expect(await within(panel).findByText('Invented approval waits')).toBeInTheDocument()
    expect(within(panel).getByText('Invented earlier note')).toBeInTheDocument()
    expect(within(panel).getAllByText('Unread')).toHaveLength(2)
    expect(await bell()).toHaveAttribute('aria-expanded', 'true')
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('region', { name: 'Notifications' })).not.toBeInTheDocument()
    expect(await bell()).toHaveFocus()
  })

  it('shows loading, empty and error states in the list', async () => {
    let release: () => void = () => undefined
    const gate = new Promise<void>((done) => (release = done))
    bellApi(listRoute(() => gate.then(() => json(200, page([], 0))) as unknown as Response))
    renderApp('/')
    await userEvent.click(await bell())
    expect(await screen.findByText('Loading notifications…')).toBeInTheDocument()
    release()
    expect(await screen.findByText('No notifications')).toBeInTheDocument()
    vi.unstubAllGlobals()

    bellApi(listRoute(() => json(500, { error: { code: 'boom', message: 'Server problem.' } })))
    await userEvent.click(await bell()) // close
    await userEvent.click(await bell()) // open again: a fresh load
    const alert = await screen.findByText('This could not be loaded')
    expect(alert.closest('[role="alert"]')).toHaveTextContent('Server problem.')
  })

  it('marks one read, and all read, and the count follows', async () => {
    let unread = 2
    const fetch = bellApi(
      on('GET', '/notifications/unread-count', () => json(200, { unread, poll_seconds: 60, enabled: true })),
      on('POST', '/notifications/2/read', () => {
        unread = 1
        return json(200, { ...NOTES[1], is_read: true, read_at: '2026-12-16T05:00:00Z' })
      }),
      on('POST', '/notifications/read-all', () => {
        unread = 0
        return json(200, { marked: 1, unread: 0 })
      }),
    )
    renderApp('/')
    await userEvent.click(await bell())
    const panel = await screen.findByRole('region', { name: 'Notifications' })
    await userEvent.click(await within(panel).findByRole('button', { name: 'Mark read: Invented stock runs low' }))
    expect(callsTo(fetch, 'POST', '/notifications/2/read')).toHaveLength(1)
    await waitFor(async () => expect(await bell()).toHaveAccessibleName('Notifications, 1 unread'))
    await userEvent.click(within(panel).getByRole('button', { name: 'Mark all read' }))
    expect(callsTo(fetch, 'POST', '/notifications/read-all')).toHaveLength(1)
    await waitFor(async () => expect(await bell()).toHaveAccessibleName('Notifications, 0 unread'))
  })

  it('opens the record through its link and marks it read', async () => {
    const fetch = bellApi(on('POST', '/notifications/1/read', () => json(200, { ...NOTES[0], is_read: true })))
    renderApp('/')
    await userEvent.click(await bell())
    const panel = await screen.findByRole('region', { name: 'Notifications' })
    await userEvent.click(await within(panel).findByRole('link', { name: 'Open: Invented approval waits' }))
    expect(await screen.findByRole('heading', { name: 'Users and roles' })).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/notifications/1/read')).toHaveLength(1)
    expect(screen.queryByRole('region', { name: 'Notifications' })).not.toBeInTheDocument()
  })

  it('is hidden while the organisation has the bell switched off', async () => {
    const fetch = bellApi(on('GET', '/notifications/unread-count', () => json(200, { unread: 0, poll_seconds: 60, enabled: false })))
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Welcome, Test' })).toBeInTheDocument()
    await waitFor(() => expect(callsTo(fetch, 'GET', '/notifications/unread-count').length).toBeGreaterThan(0))
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Notifications/ })).not.toBeInTheDocument())
    expect(fetch.mock.calls.filter(([u]) => String(u).startsWith('/api/v1/notifications?'))).toHaveLength(0)
  })
})

