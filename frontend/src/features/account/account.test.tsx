import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-02-T05: the change-password screen, the forced change after a reset, and the shell branding.
// Invented data only.

const PENDING = { ...ME, must_change_password: true }

beforeEach(() => sessionStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  document.documentElement.style.removeProperty('--accent')
  document.documentElement.removeAttribute('data-accent')
})

describe('change password', () => {
  it('sends a user with a temporary password to the change screen, then into the app', async () => {
    const fetch = fakeFetch(
      on('POST', '/auth/refresh', () => json(200, token(PENDING))),
      on('POST', '/auth/change-password', () => new Response(null, { status: 204 })),
      on('GET', '/auth/me', () => json(200, ME)),
    )
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Change your password' })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText(/Current password/), 'Temp-pass-77')
    await userEvent.type(screen.getByLabelText(/^New password/), 'My-own-pass-2026')
    await userEvent.type(screen.getByLabelText(/Confirm new password/), 'My-own-pass-2026')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByRole('heading', { name: 'Welcome, Test' })).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/auth/change-password')[0]?.body).toEqual({ current: 'Temp-pass-77', new: 'My-own-pass-2026' })
    expect(screen.queryByText(/Please change your password/)).not.toBeInTheDocument()
  })

  it('keeps a user with a temporary password on the change screen whatever address they open', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token({ ...PENDING, permissions: ['admin.users.view'] }))))
    renderApp('/admin/users')
    expect(await screen.findByRole('heading', { name: 'Change your password' })).toBeInTheDocument()
  })

  it('checks that the two new passwords match before calling the server', async () => {
    const fetch = fakeFetch(on('POST', '/auth/refresh', () => json(200, token(PENDING))))
    renderApp('/account/password')
    await userEvent.type(await screen.findByLabelText(/Current password/), 'Temp-pass-77')
    await userEvent.type(screen.getByLabelText(/^New password/), 'My-own-pass-2026')
    await userEvent.type(screen.getByLabelText(/Confirm new password/), 'Something-else-1')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByText('The two new passwords do not match')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/auth/change-password')).toHaveLength(0)
  })

  it('shows a wrong current password under its field', async () => {
    fakeFetch(
      on('POST', '/auth/refresh', () => json(200, token(PENDING))),
      on('POST', '/auth/change-password', () =>
        json(422, { error: { code: 'current_password_incorrect', message: 'The current password is incorrect.', field: 'current' } }),
      ),
    )
    renderApp('/account/password')
    await userEvent.type(await screen.findByLabelText(/Current password/), 'Wrong-pass-1')
    await userEvent.type(screen.getByLabelText(/^New password/), 'My-own-pass-2026')
    await userEvent.type(screen.getByLabelText(/Confirm new password/), 'My-own-pass-2026')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByText('The current password is incorrect.')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText(/Current password/)).toHaveAttribute('aria-invalid', 'true'))
  })

  it('links the password notice to the change screen', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token(PENDING))))
    renderApp('/account/password')
    const notice = (await screen.findByText(/Please change your password/)).closest('div') as HTMLElement
    expect(within(notice).getByRole('link', { name: 'Change it now' })).toHaveAttribute('href', '/account/password')
  })

  it('lets any signed-in user open the change screen', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token())))
    renderApp('/account/password')
    expect(await screen.findByRole('heading', { name: 'Change your password' })).toBeInTheDocument()
  })
})

describe('shell branding', () => {
  it('shows the branding name and logo and sets the accent colour', async () => {
    fakeFetch(
      on('POST', '/auth/refresh', () =>
        json(200, token({
          ...ME,
          branding: {
            display_name: 'Test Glow Clinic', accent_colour: '#7a3e9d', bill_header_lines: null,
            logo_url: '/api/v1/files/link/test-token', logo_expires_in: 300,
          },
        })),
      ),
    )
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByText('Test Glow Clinic')).toBeInTheDocument()
    expect(within(nav).getByRole('img', { name: 'Test Glow Clinic logo' })).toHaveAttribute('src', '/api/v1/files/link/test-token')
    expect(document.documentElement.style.getPropertyValue('--accent')).toBe('#7a3e9d')
  })

  it('ignores an accent that is not a #RRGGBB colour', async () => {
    fakeFetch(
      on('POST', '/auth/refresh', () =>
        json(200, token({ ...ME, branding: { ...ME.branding, accent_colour: 'red;x' } })),
      ),
    )
    renderApp('/')
    await screen.findByRole('navigation', { name: 'Main menu' })
    expect(document.documentElement.style.getPropertyValue('--accent')).toBe('')
  })
})
