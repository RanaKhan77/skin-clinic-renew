import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../lib/auth'
import { makeQueryClient } from '../lib/queryClient'
import { fakeFetch, json, ME, on, token } from '../test/fakeApi'
import { AppRoutes } from './App'

const NOT_SIGNED_IN = json(401, { error: { code: 'not_signed_in', message: 'Please sign in.' } })

function renderApp(path = '/') {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('sign-in', () => {
  it('sends a signed-out visitor to the sign-in page', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => NOT_SIGNED_IN.clone()))
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('checks the fields on the screen before calling the server', async () => {
    const fetch = fakeFetch(on('POST', '/auth/refresh', () => NOT_SIGNED_IN.clone()))
    renderApp('/sign-in')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText('Enter your username or mobile number')).toBeInTheDocument()
    expect(screen.getByText('Enter your password')).toBeInTheDocument()
    expect(screen.getByLabelText(/Username or mobile/)).toHaveAttribute('aria-invalid', 'true')
    expect(fetch.mock.calls.filter(([u]) => String(u).endsWith('/auth/login'))).toHaveLength(0)
  })

  it('shows the server message when sign-in fails', async () => {
    fakeFetch(
      on('POST', '/auth/refresh', () => NOT_SIGNED_IN.clone()),
      on('POST', '/auth/login', () => json(401, { error: { code: 'sign_in_failed', message: 'Username or password is incorrect.' } })),
    )
    renderApp('/sign-in')
    await userEvent.type(await screen.findByLabelText(/Username or mobile/), 'someone')
    await userEvent.type(screen.getByLabelText(/Password/), 'wrong-pass')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Username or password is incorrect.')
  })

  it('signs in and opens the shell with the permitted menu', async () => {
    fakeFetch(
      on('POST', '/auth/refresh', () => NOT_SIGNED_IN.clone()),
      on('POST', '/auth/login', () => json(200, token())),
    )
    renderApp('/sign-in')
    await userEvent.type(await screen.findByLabelText(/Username or mobile/), 'test.admin')
    await userEvent.type(screen.getByLabelText(/Password/), 'Test-pass-2026')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Welcome, Test' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Home' })).toHaveAttribute('aria-current', 'page')
  })
})

describe('shell', () => {
  it('restores the session from the refresh cookie and offers the branch picker', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token())))
    renderApp('/')
    const picker = await screen.findByLabelText('Branch')
    expect(picker).toHaveValue('11')
    await userEvent.selectOptions(picker, '12')
    expect(sessionStorage.getItem('renew.branch')).toBe('12')
    expect(screen.getAllByText('Test Branch Two · TB2').length).toBeGreaterThan(0)
  })

  it('hides the branch picker when the user holds one branch', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token({ ...ME, branches: [ME.branches[0]!] }))))
    renderApp('/')
    await screen.findByRole('heading', { name: 'Welcome, Test' })
    expect(screen.queryByLabelText('Branch')).not.toBeInTheDocument()
  })

  it('shows the password notice when a change is required', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token({ ...ME, must_change_password: true }))))
    renderApp('/')
    expect(await screen.findByText(/Please change your password/)).toBeInTheDocument()
  })

  it('signs out and returns to sign-in', async () => {
    fakeFetch(
      on('POST', '/auth/refresh', () => json(200, token())),
      on('POST', '/auth/logout', () => new Response(null, { status: 204 })),
    )
    renderApp('/')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('shows a not-found page for an unknown address', async () => {
    fakeFetch(on('POST', '/auth/refresh', () => json(200, token())))
    renderApp('/no-such-page')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })
})
