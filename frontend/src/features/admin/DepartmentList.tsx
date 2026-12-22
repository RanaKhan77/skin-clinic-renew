import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Panel } from '../../components/ui/Card'
import { Checkbox } from '../../components/ui/Checkbox'
import { DataTable, NameCell, RowActions } from '../../components/ui/DataTable'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Badge, Note } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError, newRequestId } from '../../lib/api'
import { keys, useDepartments, type AdminBranch, type Department } from './adminApi'

// Departments of one branch (F-02-T05; PRD req. 3; REQ-ACC-001). Code unique in the branch;
// never deleted, only deactivated (inv#5). Not in the prototype: drawn in its list style.

export function DepartmentList({ branch, canManage, onClose }: { branch: AdminBranch; canManage: boolean; onClose: () => void }) {
  const departments = useDepartments(branch.id)
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState<Department | null>(null)
  const [formKey, setFormKey] = useState(0)

  const done = async () => {
    setEditing(null)
    setFormKey((k) => k + 1)
    await queryClient.invalidateQueries({ queryKey: keys.departments(branch.id) })
  }

  const list = departments.data ?? []
  return (
    <SidePanel
      wide
      dirty={false}
      title={`Departments · ${branch.name}`}
      onClose={onClose}
      footer={<PanelCancel>Done</PanelCancel>}
    >
      <div className="flex flex-col gap-4">
        <Panel>
          {departments.isPending ? (
            <LoadingState label="Loading departments…" />
          ) : departments.isError ? (
            <ErrorState message={departments.error.message} onRetry={() => void departments.refetch()} />
          ) : list.length === 0 ? (
            <EmptyState title="No departments yet">{canManage ? 'Add the first one below.' : undefined}</EmptyState>
          ) : (
            <DataTable
              label="Departments"
              rows={list}
              rowKey={(d) => d.id}
              muted={(d) => !d.is_active}
              columns={[
                { key: 'code', header: 'Code', cell: (d) => d.code },
                { key: 'name', header: 'Name', cell: (d) => <NameCell name={d.name} /> },
                {
                  key: 'status',
                  header: 'Status',
                  cell: (d) => (d.is_active ? <Badge tone="teal">Active</Badge> : <Badge tone="grey">Inactive</Badge>),
                },
                ...(canManage
                  ? [
                      {
                        key: 'actions',
                        header: 'Actions',
                        hideHeader: true,
                        align: 'right' as const,
                        cell: (d: Department) => (
                          <RowActions>
                            <Button size="sm" aria-label={`Edit ${d.name}`} onClick={() => setEditing(d)}>
                              Edit
                            </Button>
                          </RowActions>
                        ),
                      },
                    ]
                  : []),
              ]}
            />
          )}
        </Panel>
        {canManage ? (
          <DepartmentForm
            key={editing ? `edit-${editing.id}` : `new-${formKey}`}
            branch={branch}
            department={editing}
            onCancel={() => setEditing(null)}
            onSaved={() => void done()}
          />
        ) : null}
      </div>
    </SidePanel>
  )
}

function DepartmentForm({
  branch,
  department,
  onCancel,
  onSaved,
}: {
  branch: AdminBranch
  department: Department | null
  onCancel: () => void
  onSaved: () => void
}) {
  const [requestId] = useState(newRequestId)
  const [code, setCode] = useState(department?.code ?? '')
  const [name, setName] = useState(department?.name ?? '')
  const [active, setActive] = useState(department?.is_active ?? true)
  const [errors, setErrors] = useState<{ code?: string; name?: string }>({})
  const [error, setError] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: () =>
      department
        ? api<Department>(`/admin/departments/${department.id}`, {
            method: 'PATCH',
            json: { code: code.trim(), name: name.trim(), is_active: active, version: department.version },
          })
        : api<Department>(`/admin/branches/${branch.id}/departments`, {
            json: { code: code.trim(), name: name.trim() },
            idempotencyKey: requestId,
          }),
    onSuccess: onSaved,
    onError: (err) => {
      if (err instanceof ApiError && (err.field === 'code' || err.field === 'name')) setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    const found: { code?: string; name?: string } = {}
    if (!code.trim()) found.code = 'Enter the code'
    if (!name.trim()) found.name = 'Enter the name'
    setErrors(found)
    if (!found.code && !found.name) save.mutate()
  }

  return (
    <form
      noValidate
      aria-label={department ? `Edit department ${department.name}` : 'Add a department'}
      className="grid items-start gap-3 md:grid-cols-[1fr_2fr_auto]"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <h3 className="md:col-span-3">{department ? `Edit department · ${department.name}` : 'Add a department'}</h3>
      {error ? (
        <div className="md:col-span-3">
          <Note tone="error">{error}</Note>
        </div>
      ) : null}
      <TextField label="Department code" required value={code} onChange={(e) => setCode(e.target.value)} error={errors.code} />
      <TextField label="Department name" required value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
      <div className="flex flex-wrap gap-2 md:self-end">
        {department ? (
          <>
            <Button onClick={onCancel}>Cancel</Button>
            <Button type="submit" variant="primary" busy={save.isPending}>
              Save department
            </Button>
          </>
        ) : (
          <Button type="submit" variant="primary" busy={save.isPending}>
            Add department
          </Button>
        )}
      </div>
      {department ? (
        <Checkbox
          className="md:col-span-3"
          label="Active (untick to deactivate; history is kept)"
          checked={active}
          onChange={(e) => setActive(e.target.checked)}
        />
      ) : null}
    </form>
  )
}
