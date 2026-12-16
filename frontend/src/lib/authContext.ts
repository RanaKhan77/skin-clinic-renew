import { createContext, useContext } from 'react'

export type Branch = { id: number; code: string; name: string }
/** The shell's branding: the active branch's value, else the organisation's (REQ-ACC-008). */
export type MeBranding = {
  display_name: string
  accent_colour: string | null
  bill_header_lines: string | null
  /** Signed, expiring link to the logo file. */
  logo_url: string | null
  logo_expires_in: number | null
}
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
  branding: MeBranding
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
  /** Reads /auth/me again (after a password change, a branch change or a change of rights). */
  reloadUser: () => Promise<void>
}

export const AuthContext = createContext<AuthValue | null>(null)

export function useAuth(): AuthValue {
  const v = useContext(AuthContext)
  if (!v) throw new Error('useAuth must be used inside AuthProvider')
  return v
}
