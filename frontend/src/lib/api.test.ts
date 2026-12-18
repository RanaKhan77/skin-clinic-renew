import { afterEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch, json, on } from '../test/fakeApi'
import { api, ApiError, connectSession } from './api'

afterEach(() => {
  connectSession(null)
  vi.unstubAllGlobals()
})

describe('api', () => {
  it('calls the relative /api/v1 path with the token and branch', async () => {
    const fetch = fakeFetch(on('GET', '/things', () => json(200, { ok: true })))
    connectSession({ getToken: () => 'abc', getBranchId: () => 7, refresh: async () => false, onSignedOut: () => {} })
    await expect(api('/things')).resolves.toEqual({ ok: true })
    const init = fetch.mock.calls[0]![1] as RequestInit
    const headers = init.headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer abc')
    expect(headers['X-Branch-Id']).toBe('7')
  })

  it('refreshes once on 401 and retries', async () => {
    let first = true
    fakeFetch(
      on('GET', '/things', () => {
        if (first) {
          first = false
          return json(401, { error: { code: 'not_signed_in', message: 'Please sign in.' } })
        }
        return json(200, { ok: 2 })
      }),
    )
    const refresh = vi.fn(async () => true)
    connectSession({ getToken: () => 't', getBranchId: () => null, refresh, onSignedOut: () => {} })
    await expect(api('/things')).resolves.toEqual({ ok: 2 })
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('signs out when the refresh fails', async () => {
    fakeFetch(on('GET', '/things', () => json(401, { error: { code: 'not_signed_in', message: 'Please sign in.' } })))
    const onSignedOut = vi.fn()
    connectSession({ getToken: () => 't', getBranchId: () => null, refresh: async () => false, onSignedOut })
    await expect(api('/things')).rejects.toMatchObject({ status: 401, code: 'not_signed_in' })
    expect(onSignedOut).toHaveBeenCalled()
  })

  it('turns the server error format into ApiError with the field', async () => {
    fakeFetch(on('POST', '/things', () => json(422, { error: { code: 'validation_error', message: 'Too short', field: 'name', request_id: 'r1' } })))
    const err = await api('/things', { json: { name: 'x' } }).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ code: 'validation_error', field: 'name', message: 'Too short', requestId: 'r1' })
  })

  it('keeps the details an error carries for the screen to act on (possible duplicates)', async () => {
    fakeFetch(
      on('POST', '/things', () =>
        json(409, { error: { code: 'possible_duplicates', message: 'Possible duplicates.', field: null, details: { items: [{ id: 1 }] } } }),
      ),
    )
    const err = await api('/things', { json: {} }).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).details).toEqual({ items: [{ id: 1 }] })
  })

  it('has no details when the error carries none', async () => {
    fakeFetch(on('POST', '/things', () => json(422, { error: { code: 'required', message: 'Name is required.', field: 'name' } })))
    const err = await api('/things', { json: {} }).catch((e: unknown) => e)
    expect((err as ApiError).details).toBeNull()
  })

  it('reports a network failure in plain words', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    await expect(api('/things')).rejects.toMatchObject({ code: 'network_error' })
  })

  it('sends the request id header for repeat-safe actions', async () => {
    const fetch = fakeFetch(on('POST', '/things', () => json(201, {})))
    await api('/things', { json: {}, idempotencyKey: 'req-12345678' })
    expect((fetch.mock.calls[0]![1] as RequestInit).headers).toMatchObject({ 'Idempotency-Key': 'req-12345678' })
  })
})
