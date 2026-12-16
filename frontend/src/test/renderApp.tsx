import { QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { AppRoutes } from '../app/App'
import { AuthProvider } from '../lib/auth'
import { makeQueryClient } from '../lib/queryClient'

/** The whole app at one address, with a fresh query cache (no retries, so errors show at once).
 *  Returns the query client too, so a test can make a query refetch. */
export function renderApp(path = '/') {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } })
  const view = render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
  return { ...view, client }
}
