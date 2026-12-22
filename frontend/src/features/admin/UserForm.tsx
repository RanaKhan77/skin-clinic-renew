import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { ChoiceGroup } from '../../components/ui/ChoiceGroup'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError, newRequestId } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { useBranchChoices, useDepartmentsOf, type AdminUser, type Role } from './adminApi'

// Add and edit a user (F-02-T05; PRD req. 4; REQ-ACC-002, REQ-ACC-004). Roles, branches (or all
// branches) with a default, and departments of those branches. A new user may get a temporary
// password; without one they cannot sign in until an administrator sets one.

type Errors = Partial<Record<'full_name' | 'username' | 'mobile' | 'email' | 'roles' | 'branches' | 'temporary_password', string>>

const FIELDS = new Set(['full_name', 'username', 'mobile', 'email', 'temporary_password'])

export function UserForm({
  user,
  roles,
  onClose,
  onSaved,
}: {
  user: AdminUser | null
  roles: Role[]
  onClose: () => void
  onSaved: (user: AdminUser) => void
}) {
  const { branches, canSeeDepartments } = useBranchChoices()
  const { user: me, reloadUser } = useAuth()
  const [requestId] = useState(newRequestId)
  const [fullName, setFullName] = useState(user?.full_name ?? '')
  const [username, setUsername] = useState(user?.username ?? '')
  const [mobile, setMobile] = useState(user?.mobile ?? '')
  const [email, setEmail] = useState(user?.email ?? '')
  const [roleIds, setRoleIds] = useState<number[]>(user?.role_ids ?? [])
  const [allBranches, setAllBranches] = useState(user?.all_branches ?? false)
  const [branchIds, setBranchIds] = useState<number[]>(user?.branch_ids ?? [])
  const [defaultBranch, setDefaultBranch] = useState<number | null>(user?.default_branch_id ?? null)
  const [departmentIds, setDepartmentIds] = useState<number[]>(user?.department_ids ?? [])
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState<string | null>(null)

  // Roles: the active ones, and any inactive one the user still holds (so it can be removed).
  const roleChoices = roles.filter((r) => r.is_active || roleIds.includes(r.id))
  const branchChoices = branches.filter((b) => b.is_active || branchIds.includes(b.id))
  // With all branches the server checks departments against the organisation's active branches.
  const reachable = allBranches ? branchChoices.filter((b) => b.is_active).map((b) => b.id) : branchIds
  const departmentQueries = useDepartmentsOf(reachable, canSeeDepartments)
  const departments = departmentQueries
    .flatMap((q) => q.data ?? [])
    .filter((d) => d.is_active || departmentIds.includes(d.id))
  const departmentsLoading = departmentQueries.some((q) => q.isPending && q.fetchStatus !== 'idle')
  const codeOf = new Map(branches.map((b) => [b.id, b.code]))
  // The server accepts a default branch only from branch_ids, which is empty with all branches,
  // so an all-branches user has no default (the Default branch list is not shown then).
  const effectiveDefault = allBranches
    ? null
    : defaultBranch !== null && branchIds.includes(defaultBranch)
      ? defaultBranch
      : (branchIds[0] ?? null)

  const toggle = (list: number[], id: number, on: boolean) => (on ? [...list, id] : list.filter((x) => x !== id))

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      user
        ? api<AdminUser>(`/admin/users/${user.id}`, { method: 'PATCH', json: { ...body, version: user.version } })
        : api<AdminUser>('/admin/users', { json: body, idempotencyKey: requestId }),
    onSuccess: (saved) => {
      // Your own roles and branches take effect at the next request: read /auth/me again so the
      // menu and can() follow at once (PRD req. 8), as the permission matrix does after its save.
      if (user && me && user.id === me.id) void reloadUser()
      onSaved(saved)
    },
    onError: (err) => {
      if (err instanceof ApiError && err.field && FIELDS.has(err.field)) setErrors({ [err.field]: err.message })
      else if (err instanceof ApiError && err.field === 'role_ids') setErrors({ roles: err.message })
      else if (err instanceof ApiError && (err.field === 'branch_ids' || err.field === 'default_branch_id' || err.field === 'department_ids'))
        setErrors({ branches: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    const found: Errors = {}
    if (!fullName.trim()) found.full_name = 'Enter the full name'
    if (!username.trim()) found.username = 'Enter the username'
    if (roleIds.length === 0) found.roles = 'Pick at least one role'
    if (!allBranches && branchIds.length === 0) found.branches = 'Pick at least one branch, or all branches'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const reachableDepartments = new Set(departments.map((d) => d.id))
    const body: Record<string, unknown> = {
      full_name: fullName.trim(),
      username: username.trim(),
      mobile: mobile.trim() || null,
      email: email.trim() || null,
      role_ids: roleIds,
      all_branches: allBranches,
      branch_ids: allBranches ? [] : branchIds,
      default_branch_id: effectiveDefault,
      // Departments of a branch no longer chosen are dropped (the server refuses them anyway).
      department_ids: canSeeDepartments ? departmentIds.filter((id) => reachableDepartments.has(id)) : departmentIds,
    }
    if (!user && password) body.temporary_password = password
    save.mutate(body)
  }

  return (
    <SidePanel
      wide
      title={user ? `Edit user · ${user.full_name}` : 'New user'}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="grid gap-4 md:grid-cols-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? (
          <div className="md:col-span-3">
            <Note tone="error">{error}</Note>
          </div>
        ) : null}
        <TextField label="Full name" required value={fullName} onChange={(e) => setFullName(e.target.value)} error={errors.full_name} />
        <TextField
          label="Username"
          required
          autoComplete="off"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          error={errors.username}
          hint="Used to sign in"
        />
        <TextField label="Mobile" type="tel" inputMode="numeric" value={mobile} onChange={(e) => setMobile(e.target.value)} error={errors.mobile} />
        <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} className="md:col-span-3" />

        <ChoiceGroup legend="Roles" error={errors.roles} className="md:col-span-3">
          {roleChoices.map((r) => (
            <Checkbox
              key={r.id}
              variant="chip"
              label={r.name}
              checked={roleIds.includes(r.id)}
              onChange={(e) => setRoleIds(toggle(roleIds, r.id, e.target.checked))}
            />
          ))}
        </ChoiceGroup>

        <ChoiceGroup legend="Branches and locations" error={errors.branches} className="md:col-span-3">
          <Checkbox variant="chip" label="All branches" checked={allBranches} onChange={(e) => setAllBranches(e.target.checked)} />
          {allBranches
            ? null
            : branchChoices.map((b) => (
                <Checkbox
                  key={b.id}
                  variant="chip"
                  label={`${b.code} · ${b.name}`}
                  checked={branchIds.includes(b.id)}
                  onChange={(e) => setBranchIds(toggle(branchIds, b.id, e.target.checked))}
                />
              ))}
        </ChoiceGroup>

        {allBranches ? null : (
          <Select
            label="Default branch"
            className="md:col-span-1"
            disabled={branchIds.length === 0}
            value={effectiveDefault ?? ''}
            onChange={(e) => setDefaultBranch(Number(e.target.value))}
            options={
              branchIds.length === 0
                ? [{ value: '', label: 'Choose a branch first' }]
                : branchIds.map((id) => ({ value: id, label: branchChoices.find((b) => b.id === id)?.name ?? `#${id}` }))
            }
            hint="Opens first after sign-in"
          />
        )}

        {canSeeDepartments ? (
          <ChoiceGroup legend="Departments" className={allBranches ? 'md:col-span-3' : 'md:col-span-2'}>
            {departmentsLoading ? (
              <Hint>Loading departments…</Hint>
            ) : departments.length === 0 ? (
              <Hint>
                {reachable.length === 0 ? 'Choose a branch to see its departments.' : 'The chosen branches have no departments.'}
              </Hint>
            ) : (
              departments.map((d) => (
                <Checkbox
                  key={d.id}
                  variant="chip"
                  label={`${d.name} (${codeOf.get(d.branch_id) ?? d.branch_id})`}
                  checked={departmentIds.includes(d.id)}
                  onChange={(e) => setDepartmentIds(toggle(departmentIds, d.id, e.target.checked))}
                />
              ))
            )}
          </ChoiceGroup>
        ) : null}

        {user ? (
          <Hint className="md:col-span-3">
            Block, unblock and password reset are on the user&apos;s row. Changes to roles apply at the user&apos;s next action.
          </Hint>
        ) : (
          <TextField
            label="Temporary password"
            type="password"
            autoComplete="new-password"
            className="md:col-span-3"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            error={errors.temporary_password}
            hint="Optional. The user must choose their own at the first sign-in. Without it they cannot sign in until you set one."
          />
        )}
      </form>
    </SidePanel>
  )
}
