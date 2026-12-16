// Sign-in state for the whole app (TR-FE-01, TR-FE-04, TR-FE-13).
// - The access token is kept in memory only and refreshed silently before it ends.
// - On page load the session is restored from the httpOnly refresh cookie, if it is still valid.
// - Only the chosen branch id is kept in sessionStorage; no patient data is stored in the browser.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, connectSession } from './api'
import { AuthContext, type AuthStatus, type AuthValue, type Me, type TokenOut } from './authContext'

const BRANCH_KEY = 'renew.branch'

function storedBranch(): number | null {
  const v = Number(sessionStorage.getItem(BRANCH_KEY))
  return Number.isFinite(v) && v > 0 ? v : null
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<Me | null>(null)
  const [branchId, setBranchId] = useState<number | null>(storedBranch)
  const token = useRef<string | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const refreshing = useRef<Promise<boolean> | null>(null)
  const refreshRef = useRef<() => Promise<boolean>>(async () => false)
  const branchRef = useRef<number | null>(storedBranch())

  const chooseBranch = useCallback((id: number | null) => {
    branchRef.current = id
    setBranchId(id)
    if (id) sessionStorage.setItem(BRANCH_KEY, String(id))
    else sessionStorage.removeItem(BRANCH_KEY)
  }, [])

  const clear = useCallback(() => {
    token.current = null
    window.clearTimeout(timer.current)
    setUser(null)
    setStatus('signedOut')
  }, [])

  const accept = useCallback(
    (out: TokenOut) => {
      token.current = out.access_token
      setUser(out.user)
      setStatus('signedIn')
      if (!out.user.branches.some((b) => b.id === branchRef.current)) chooseBranch(out.user.active_branch_id)
      window.clearTimeout(timer.current)
      // Refresh a minute before the access token ends.
      timer.current = window.setTimeout(() => void refreshRef.current(), Math.max(30, out.expires_in - 60) * 1000)
    },
    [chooseBranch],
  )

  const refresh = useCallback(async (): Promise<boolean> => {
    if (!refreshing.current) {
      refreshing.current = api<TokenOut>('/auth/refresh', { method: 'POST' })
        .then((out) => {
          accept(out)
          return true
        })
        .catch(() => {
          clear()
          return false
        })
        .finally(() => {
          refreshing.current = null
        })
    }
    return refreshing.current
  }, [accept, clear])

  useEffect(() => {
    refreshRef.current = refresh
    connectSession({
      getToken: () => token.current,
      getBranchId: () => branchRef.current,
      refresh,
      onSignedOut: clear,
    })
    void refresh() // restore the session after a page reload
    return () => {
      connectSession(null)
      window.clearTimeout(timer.current)
    }
  }, [refresh, clear])

  const signIn = useCallback(
    async (login: string, password: string) => {
      accept(await api<TokenOut>('/auth/login', { json: { login, password } }))
    },
    [accept],
  )

  const signOut = useCallback(async () => {
    try {
      await api('/auth/logout', { method: 'POST' })
    } catch {
      // Already signed out on the server (for example the session ended); finish locally.
    } finally {
      chooseBranch(null)
      clear()
    }
  }, [clear, chooseBranch])

  const reloadUser = useCallback(async () => {
    try {
      const me = await api<Me>('/auth/me')
      setUser(me)
    } catch {
      // Keep what is shown; the next request reports a real problem (for example a sign-out).
    }
  }, [])

  // The branding follows the active branch, so a branch change reads /auth/me again.
  const setBranch = useCallback(
    (id: number) => {
      chooseBranch(id)
      void reloadUser()
    },
    [chooseBranch, reloadUser],
  )

  const value = useMemo<AuthValue>(() => {
    const perms = new Set(user?.permissions ?? [])
    return {
      status,
      user,
      branch: user?.branches.find((b) => b.id === branchId) ?? null,
      can: (p) => perms.has(p),
      signIn,
      signOut,
      setBranch,
      reloadUser,
    }
  }, [status, user, branchId, signIn, signOut, setBranch, reloadUser])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
