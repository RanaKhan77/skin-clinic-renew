import { createContext, useContext } from 'react'

export type Branch = { id: number; code: string; name: string }
export type Me = {
  id: number
  username: string
  full_name: string
  organisation_id: number
  must_change_password: boolean
  permissions: string[]
  branches: Branch[]
  active_branch_id: number | null
  idle_lock_minutes: number
}
export type TokenOut = { access_token: string; token_type: string; expires_in: number; user: Me }

export type AuthStatus = 'loading' | 'signedOut' | 'signedIn'
export type AuthValue = {
  status: AuthStatus
  user: Me | null
  branch: Branch | null
  can: (permission: string) => boolean
  signIn: (login: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  setBranch: (branchId: number) => void
}

export const AuthContext = createContext<AuthValue | null>(null)

export function useAuth(): AuthValue {
  const v = useContext(AuthContext)
  if (!v) throw new Error('useAuth must be used inside AuthProvider')
  return v
}
