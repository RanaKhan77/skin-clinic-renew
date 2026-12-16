import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { FilterBar } from '../../components/ui/FilterBar'
import { Avatar, Badge, Hint, Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { matchesSearch } from '../../lib/search'
import { keys, useBranchChoices, useRoles, useUsers, type AdminUser } from './adminApi'
import { LicenceWarning } from './LicenceWarning'
import { PermissionMatrix } from './PermissionMatrix'
import { UserForm } from './UserForm'

// Admin › Users and roles (F-02-T05; PRD req. 4-7, 12, 14; prototype "Users & roles").
// Change actions show only with admin.users.manage; the matrix is editable only with
// admin.roles.manage. The server checks every action again (inv#3).

type Open = { kind: 'form'; user: AdminUser | null } | { kind: 'reset' | 'block'; user: AdminUser } | null

export function UsersPage() {
  const { can, user: me } = useAuth()
  const canManage = can('admin.users.manage')
  const users = useUsers()
  const roles = useRoles()
  const { branches } = useBranchChoices()
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [open, setOpen] = useState<Open>(null)
  const [flash, setFlash] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)

  const roleName = useMemo(() => new Map((roles.data ?? []).map((r) => [r.id, r.name])), [roles.data])
  const branchCode = useMemo(() => new Map(branches.map((b) => [b.id, b.code])), [branches])
  const activeRoles = (roles.data ?? []).filter((r) => r.is_active)
  const all = users.data ?? []

  const rolesOf = (u: AdminUser) => u.role_ids.map((id) => roleName.get(id) ?? `Role ${id}`)
  const shown = all.filter((u) => {
    const inFilter =
      filter === 'all' ||
      (filter === 'blocked' ? u.is_blocked : u.role_ids.includes(Number(filter.replace('role-', ''))))
    return inFilter && matchesSearch(search, u.full_name, u.username, u.mobile, u.email, ...rolesOf(u))
  })

  const unblock = useMutation({
    mutationFn: (u: AdminUser) => api<AdminUser>(`/admin/users/${u.id}/unblock`, { method: 'POST' }),
    onSuccess: async (_, u) => {
      setFlash({ tone: 'ok', text: `${u.full_name} can sign in again.` })
      await queryClient.invalidateQueries({ queryKey: keys.users })
    },
    onError: (err) => setFlash({ tone: 'error', text: err instanceof ApiError ? err.message : String(err) }),
  })

  const saved = async (text: string) => {
    setOpen(null)
    setFlash({ tone: 'ok', text })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.users }),
      queryClient.invalidateQueries({ queryKey: keys.licence }),
    ])
  }

  return (
    <>
      <PageHeader
        title="Users and roles"
        description="A user can hold several roles and see one or more branches"
        actions={
          canManage ? (
            <Button variant="primary" icon="plus" onClick={() => setOpen({ kind: 'form', user: null })}>
              Add user
            </Button>
          ) : null
        }
      />
      <LicenceWarning />
      {flash ? <Note tone={flash.tone}>{flash.text}</Note> : null}
      <Card>
        {users.isPending ? (
          <LoadingState label="Loading users…" />
        ) : users.isError ? (
          <ErrorState message={users.error.message} onRetry={() => void users.refetch()} />
        ) : all.length === 0 ? (
          <EmptyState title="No users yet" icon="users">
            Users you add appear here.
          </EmptyState>
        ) : (
          <>
            <FilterBar
              searchLabel="Search name, mobile or role"
              search={search}
              onSearch={setSearch}
              chips={[
                { value: 'all', label: 'All', count: all.length },
                ...activeRoles.map((r) => ({
                  value: `role-${r.id}`,
                  label: r.name,
                  count: all.filter((u) => u.role_ids.includes(r.id)).length,
                })),
                { value: 'blocked', label: 'Blocked', count: all.filter((u) => u.is_blocked).length },
              ]}
              filter={filter}
              onFilter={setFilter}
              shown={shown.length}
              unit={['user', 'users']}
            />
            <DataTable
              label="Users"
              rows={shown}
              rowKey={(u) => u.id}
              muted={(u) => u.is_blocked}
              empty={<EmptyState title="Nothing matches">Change the search or the filter.</EmptyState>}
              columns={[
                {
                  key: 'user',
                  header: 'User',
                  cell: (u) => (
                    <NameCell
                      lead={<Avatar name={u.full_name} />}
                      name={u.full_name}
                      sub={[u.username, u.mobile].filter(Boolean).join(' · ')}
                    />
                  ),
                },
                { key: 'roles', header: 'Roles', cell: (u) => rolesOf(u).join(', ') },
                {
                  key: 'branches',
                  header: 'Branches and locations',
                  cell: (u) =>
                    u.all_branches ? 'All branches' : u.branch_ids.map((id) => branchCode.get(id) ?? `#${id}`).join(', ') || '—',
                },
                {
                  key: 'status',
                  header: 'Status',
                  cell: (u) =>
                    u.is_blocked ? (
                      <Badge tone="grey">Blocked</Badge>
                    ) : u.must_change_password ? (
                      <Badge tone="amber">Password change due</Badge>
                    ) : (
                      <Badge tone="teal">Active</Badge>
                    ),
                },
                ...(canManage
                  ? [
                      {
                        key: 'actions',
                        header: 'Actions',
                        hideHeader: true,
                        align: 'right' as const,
                        cell: (u: AdminUser) => (
                          <RowActions>
                            <Button size="sm" aria-label={`Edit ${u.full_name}`} onClick={() => setOpen({ kind: 'form', user: u })}>
                              Edit
                            </Button>
                            <Button
                              size="sm"
                              aria-label={`Reset password for ${u.full_name}`}
                              onClick={() => setOpen({ kind: 'reset', user: u })}
                            >
                              Reset password
                            </Button>
                            {u.id === me?.id ? null : u.is_blocked ? (
                              <Button
                                size="sm"
                                aria-label={`Unblock ${u.full_name}`}
                                busy={unblock.isPending && unblock.variables?.id === u.id}
                                onClick={() => {
                                  setFlash(null)
                                  unblock.mutate(u)
                                }}
                              >
                                Unblock
                              </Button>
                            ) : (
                              <Button
                                size="sm"
                                variant="danger"
                                aria-label={`Block ${u.full_name}`}
                                onClick={() => setOpen({ kind: 'block', user: u })}
                              >
                                Block
                              </Button>
                            )}
                          </RowActions>
                        ),
                      },
                    ]
                  : []),
              ]}
            />
          </>
        )}
      </Card>
      <PermissionMatrix />

      {open?.kind === 'form' ? (
        <UserForm
          user={open.user}
          roles={roles.data ?? []}
          onClose={() => setOpen(null)}
          onSaved={(u) => void saved(open.user ? `${u.full_name} saved.` : `${u.full_name} added.`)}
        />
      ) : null}
      {open?.kind === 'reset' ? (
        <ResetPasswordDialog
          user={open.user}
          onClose={() => setOpen(null)}
          onDone={() => void saved(`A temporary password is set for ${open.user.full_name}.`)}
        />
      ) : null}
      {open?.kind === 'block' ? (
        <BlockDialog
          user={open.user}
          onClose={() => setOpen(null)}
          onDone={() => void saved(`${open.user.full_name} is blocked.`)}
        />
      ) : null}
    </>
  )
}

function ResetPasswordDialog({ user, onClose, onDone }: { user: AdminUser; onClose: () => void; onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [fieldError, setFieldError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const reset = useMutation({
    mutationFn: () => api<AdminUser>(`/admin/users/${user.id}/reset-password`, { json: { temporary_password: password } }),
    onSuccess: onDone,
    onError: (err) => {
      if (err instanceof ApiError && err.field === 'temporary_password') setFieldError(err.message)
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })
  const submit = () => {
    setError(null)
    setFieldError(undefined)
    if (!password) {
      setFieldError('Enter a temporary password')
      return
    }
    reset.mutate()
  }
  return (
    <Dialog
      title={`Reset password · ${user.full_name}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={reset.isPending} onClick={submit}>
            Set password
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        <TextField
          label="Temporary password"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={fieldError}
          hint="Give it to the user. They must choose their own at the next sign-in."
        />
        <Hint>The user is signed out everywhere now; the password is never shown again.</Hint>
      </form>
    </Dialog>
  )
}

function BlockDialog({ user, onClose, onDone }: { user: AdminUser; onClose: () => void; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null)
  const block = useMutation({
    mutationFn: () => api<AdminUser>(`/admin/users/${user.id}/block`, { method: 'POST' }),
    onSuccess: onDone,
    onError: (err) => setError(err instanceof ApiError ? err.message : String(err)),
  })
  return (
    <Dialog
      title={`Block ${user.full_name}?`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" busy={block.isPending} onClick={() => block.mutate()}>
            Block
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {error ? <Note tone="error">{error}</Note> : null}
        <p className="m-0">
          Blocking stops the sign-in at once and ends every open session. The user&apos;s records are kept and still show their
          name. You can unblock them later.
        </p>
      </div>
    </Dialog>
  )
}
