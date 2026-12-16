import { vi } from 'vitest'
import type { Me, TokenOut } from '../lib/authContext'

// Invented test data only.
export const ME: Me = {
  id: 1,
  username: 'test.admin',
  full_name: 'Test Admin',
  organisation_id: 1,
  must_change_password: false,
  permissions: ['audit.view'],
  branches: [
    { id: 11, code: 'TB1', name: 'Test Branch One' },
    { id: 12, code: 'TB2', name: 'Test Branch Two' },
  ],
  active_branch_id: 11,
  idle_lock_minutes: 30, // §11 default (F-03)
  branding: { display_name: 'Test Clinic', accent_colour: null, bill_header_lines: null, logo_url: null, logo_expires_in: null },
}

export const token = (user: Me = ME): TokenOut => ({ access_token: 'tok-1', token_type: 'bearer', expires_in: 900, user })

export function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export type Route = (url: string, init: RequestInit) => Response | undefined

/** Answers every signed-in screen needs and most tests do not care about: the bell's unread count
 *  in the top bar (F-21). A test that cares passes its own route, which comes first. */
const SHELL_DEFAULTS: Route[] = [
  (url, init) =>
    url === '/api/v1/notifications/unread-count' && (init.method ?? 'GET') === 'GET'
      ? json(200, { unread: 0, poll_seconds: 60, enabled: true })
      : undefined,
]

/** Replace fetch with a router of fake answers; unmatched calls fail the test. */
export function fakeFetch(...routes: Route[]) {
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input)
    for (const r of [...routes, ...SHELL_DEFAULTS]) {
      const res = r(url, init)
      if (res) return res
    }
    throw new Error(`Unexpected request ${init.method ?? 'GET'} ${url}`)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

export const on =
  (method: string, path: string, answer: (init: RequestInit) => Response): Route =>
  (url, init) =>
    url === `/api/v1${path}` && (init.method ?? 'GET') === method ? answer(init) : undefined

/** The calls made to one method and path, with their JSON bodies and headers. */
export function callsTo(fetch: ReturnType<typeof fakeFetch>, method: string, path: string) {
  return fetch.mock.calls
    .filter(([u, init]) => String(u) === `/api/v1${path}` && ((init as RequestInit | undefined)?.method ?? 'GET') === method)
    .map(([, init]) => {
      const i = (init ?? {}) as RequestInit
      return { body: i.body ? JSON.parse(String(i.body)) : undefined, headers: (i.headers ?? {}) as Record<string, string> }
    })
}
