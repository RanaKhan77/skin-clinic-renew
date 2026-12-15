import { QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router'
import { AppShell } from '../components/layout/AppShell'
import { LoadingState } from '../components/ui/States'
import { LockScreen } from '../features/auth/LockScreen'
import { SignInPage } from '../features/auth/SignInPage'
import { HomePage } from '../features/home/HomePage'
import { NotFoundPage } from '../features/home/NotFoundPage'
import { AuthProvider } from '../lib/auth'
import { useAuth } from '../lib/authContext'
import { makeQueryClient } from '../lib/queryClient'
import { useIdle } from '../lib/useIdle'

// Development only: left out of the production build.
const GalleryPage = import.meta.env.DEV
  ? lazy(() => import('../features/dev/GalleryPage').then((m) => ({ default: m.GalleryPage })))
  : () => null

function RequireSignIn({ children }: { children: ReactNode }) {
  const { status, user } = useAuth()
  const location = useLocation()
  const [locked, unlock] = useIdle(user?.idle_lock_minutes ?? 0, status === 'signedIn')
  if (status === 'loading') return <LoadingState label="Opening…" />
  if (status === 'signedOut') return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />
  return (
    <>
      <div inert={locked || undefined}>{children}</div>
      {locked ? <LockScreen onUnlock={unlock} /> : null}
    </>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignInPage />} />
      <Route
        element={
          <RequireSignIn>
            <AppShell />
          </RequireSignIn>
        }
      >
        <Route index element={<HomePage />} />
        {import.meta.env.DEV ? (
          <Route
            path="dev/ui"
            element={
              <Suspense fallback={<LoadingState />}>
                <GalleryPage />
              </Suspense>
            }
          />
        ) : null}
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

const queryClient = makeQueryClient()

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}
