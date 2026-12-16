// Shapes and reads of the F-02 admin API (backend/app/modules/access and org schemas).
import { useQueries, useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

export type AdminUser = {
  id: number
  username: string
  full_name: string
  mobile: string | null
  email: string | null
  all_branches: boolean
  role_ids: number[]
  branch_ids: number[]
  default_branch_id: number | null
  department_ids: number[]
  is_blocked: boolean
  must_change_password: boolean
  is_active: boolean
  last_sign_in_at: string | null
  version: number
}

export type Role = {
  id: number
  code: string
  name: string
  description: string | null
  is_active: boolean
  is_seeded: boolean
  permission_codes: string[]
  version: number
}

export type PermissionGroup = {
  module: string
  title: string
  permissions: { id: number; code: string; description: string }[]
}

export type BranchKind = 'clinic' | 'outside_location'

export type AdminBranch = {
  id: number
  code: string
  name: string
  kind: BranchKind
  address: string | null
  gstin: string | null
  state_id: number | null
  phone: string | null
  email: string | null
  drug_licence_numbers: string | null
  time_zone: string
  is_active: boolean
  version: number
}

export type BranchOptions = { kinds: BranchKind[]; outside_enabled: boolean }

export type Department = { id: number; branch_id: number; code: string; name: string; is_active: boolean; version: number }

export type LicenceStatus = {
  licence_holder: string | null
  support_ends_on: string | null
  users_active: number
  users_allowed: number | null
  branches_active: number
  branches_allowed: number | null
  over_users: boolean
  over_branches: boolean
  warn_enabled: boolean
}

export const KIND_LABEL: Record<BranchKind, string> = { clinic: 'Branch', outside_location: 'Outside location' }

export const keys = {
  users: ['admin', 'users'] as const,
  roles: ['admin', 'roles'] as const,
  permissions: ['admin', 'permissions'] as const,
  branches: ['admin', 'branches'] as const,
  branchOptions: ['admin', 'branches', 'options'] as const,
  departments: (branchId: number) => ['admin', 'departments', branchId] as const,
  licence: ['admin', 'licence-status'] as const,
}

export const useUsers = () => useQuery({ queryKey: keys.users, queryFn: () => api<AdminUser[]>('/admin/users') })
export const useRoles = () => useQuery({ queryKey: keys.roles, queryFn: () => api<Role[]>('/admin/roles') })
export const usePermissionCatalogue = () =>
  useQuery({ queryKey: keys.permissions, queryFn: () => api<PermissionGroup[]>('/admin/permissions') })
export const useBranches = (enabled = true) =>
  useQuery({ queryKey: keys.branches, queryFn: () => api<AdminBranch[]>('/admin/branches'), enabled })
export const useBranchOptions = () =>
  useQuery({ queryKey: keys.branchOptions, queryFn: () => api<BranchOptions>('/admin/branches/options') })
export const useDepartments = (branchId: number) =>
  useQuery({ queryKey: keys.departments(branchId), queryFn: () => api<Department[]>(`/admin/branches/${branchId}/departments`) })
export const useLicenceStatus = () =>
  useQuery({ queryKey: keys.licence, queryFn: () => api<LicenceStatus>('/admin/licence-status') })

export type BranchChoice = { id: number; code: string; name: string; is_active: boolean }

/**
 * Branches a user form may offer. With ``admin.branches.view`` the full list (inactive ones too,
 * so an existing assignment still shows its code); without it, the administrator's own branches
 * from /auth/me (the server checks every assignment either way).
 */
export function useBranchChoices(): { branches: BranchChoice[]; canSeeDepartments: boolean } {
  const { can, user } = useAuth()
  const canSee = can('admin.branches.view')
  const list = useBranches(canSee)
  if (canSee && list.data) return { branches: list.data, canSeeDepartments: true }
  return { branches: (user?.branches ?? []).map((b) => ({ ...b, is_active: true })), canSeeDepartments: false }
}

/** Departments of several branches at once (for the user form). */
export function useDepartmentsOf(branchIds: number[], enabled: boolean) {
  return useQueries({
    queries: branchIds.map((id) => ({
      queryKey: keys.departments(id),
      queryFn: () => api<Department[]>(`/admin/branches/${id}/departments`),
      enabled,
    })),
  })
}
