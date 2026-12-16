import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Fragment, useId, useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot, CardHead } from '../../components/ui/Card'
import { Checkbox } from '../../components/ui/Checkbox'
import { GrantMark, GroupRow, HoverRow, SubText, TableScroll, tableClass, tdClass, thClass } from '../../components/ui/DataTable'
import { Hint, Note } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { keys, usePermissionCatalogue, useRoles, type Role } from './adminApi'

// Permissions by role (F-02-T05; PRD req. 7-9; REQ-ACC-003). The approved difference from the
// prototype's read-only table: with admin.roles.manage each cell is a labelled checkbox, and Save
// sends every changed role with the version it loaded (inv#11). A 409 (changed by someone else,
// or the last administrator) is shown as the server's message and the edits stay on screen.
// Without admin.roles.manage the table is read-only, as in the prototype.

const same = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every((x) => b.has(x))

export function PermissionMatrix() {
  const { can, reloadUser } = useAuth()
  const editable = can('admin.roles.manage')
  const roles = useRoles()
  const catalogue = usePermissionCatalogue()
  const queryClient = useQueryClient()
  const headingId = useId()
  // Each edited role keeps the version it was loaded at, so a refetch during editing cannot move
  // the version under the edit: a save then gets 409 instead of overwriting a newer change (inv#11).
  const [edits, setEdits] = useState<Map<number, { version: number; codes: Set<string> }>>(new Map())
  const [message, setMessage] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)

  const columns = (roles.data ?? []).filter((r) => r.is_active)
  const granted = (r: Role) => edits.get(r.id)?.codes ?? new Set(r.permission_codes)

  const toggle = (r: Role, code: string, on: boolean) => {
    setMessage(null)
    const next = new Set(granted(r))
    if (on) next.add(code)
    else next.delete(code)
    setEdits((prev) => {
      const map = new Map(prev)
      const base = prev.get(r.id)?.version ?? r.version
      if (base === r.version && same(next, new Set(r.permission_codes))) map.delete(r.id)
      else map.set(r.id, { version: base, codes: next })
      return map
    })
  }

  const save = useMutation({
    mutationFn: () =>
      api<Role[]>('/admin/roles/matrix', {
        method: 'PUT',
        json: columns
          .filter((r) => edits.has(r.id))
          .map((r) => ({ role_id: r.id, version: edits.get(r.id)!.version, permission_codes: [...granted(r)].sort() })),
      }),
    onSuccess: (changed) => {
      queryClient.setQueryData<Role[]>(keys.roles, (old) =>
        (old ?? []).map((r) => changed.find((c) => c.id === r.id) ?? r),
      )
      setEdits(new Map())
      setMessage({ tone: 'ok', text: 'Permissions saved.' })
      void reloadUser() // the administrator's own rights may have changed
    },
    onError: (err) => setMessage({ tone: 'error', text: err instanceof ApiError ? err.message : String(err) }),
  })

  const discard = () => {
    setEdits(new Map())
    setMessage(null)
    void queryClient.invalidateQueries({ queryKey: keys.roles })
  }

  const dirty = edits.size > 0
  const pending = roles.isPending || catalogue.isPending
  const failed = roles.isError ? roles : catalogue.isError ? catalogue : null

  return (
    <Card>
      <CardHead
        id={headingId}
        title="Permissions by role"
        actions={<Hint>Checked on the server for every action</Hint>}
      />
      {pending ? (
        <LoadingState label="Loading permissions…" />
      ) : failed ? (
        <ErrorState message={failed.error?.message} onRetry={() => void failed.refetch()} />
      ) : columns.length === 0 ? (
        <EmptyState title="No active roles" icon="shield" />
      ) : (
        <>
          {message ? (
            <CardBody className="pb-0">
              <Note tone={message.tone}>{message.text}</Note>
            </CardBody>
          ) : null}
          <TableScroll>
            <table aria-labelledby={headingId} className={tableClass}>
              <thead>
                <tr>
                  <th scope="col" className={`${thClass} text-left`}>
                    Permission
                  </th>
                  {columns.map((r) => (
                    <th key={r.id} scope="col" className={`${thClass} text-center`}>
                      {r.name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(catalogue.data ?? []).map((group) => (
                  <Fragment key={group.module}>
                    <GroupRow title={group.title} span={columns.length + 1} />
                    {group.permissions.map((p) => (
                      <HoverRow key={p.code}>
                        <td className={tdClass}>
                          <SubText text={p.description} sub={p.code} />
                        </td>
                        {columns.map((r) => {
                          const on = granted(r).has(p.code)
                          return (
                            <td key={r.id} className={`${tdClass} text-center`}>
                              {editable ? (
                                <Checkbox
                                  hideLabel
                                  label={`${p.description} · ${r.name}`}
                                  checked={on}
                                  onChange={(e) => toggle(r, p.code, e.target.checked)}
                                />
                              ) : (
                                <GrantMark on={on} />
                              )}
                            </td>
                          )
                        })}
                      </HoverRow>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </TableScroll>
          {editable ? (
            <CardFoot>
              <div aria-live="polite" className="mr-auto self-center">
                {dirty ? <Hint>{`${edits.size} ${edits.size === 1 ? 'role' : 'roles'} changed, not saved yet`}</Hint> : null}
              </div>
              <Button disabled={!dirty || save.isPending} onClick={discard}>
                Discard changes
              </Button>
              <Button variant="primary" disabled={!dirty} busy={save.isPending} onClick={() => save.mutate()}>
                Save permissions
              </Button>
            </CardFoot>
          ) : null}
        </>
      )}
    </Card>
  )
}
