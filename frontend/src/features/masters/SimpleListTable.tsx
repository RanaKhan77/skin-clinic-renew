import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { CardFoot } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions, type Column } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError, newRequestId } from '../../lib/api'
import { useListState } from './listState'
import { MasterFormDialog } from './MasterForm'
import { cellText, PAGE_SIZE, usedText, type MasterMeta, type MasterRow } from './mastersApi'

// A simple list (prototype kind "list"): Value · Used in · Status, Rename and Deactivate/Activate
// per row, no actions on a locked value, and inline add in the footer. Never a Delete (inv#5).

const BASIC = new Set(['name', 'code', 'sort_order'])

export function SimpleListTable({ meta }: { meta: MasterMeta }) {
  const state = useListState(meta)
  const client = useQueryClient()
  const [editing, setEditing] = useState<MasterRow | null>(null)
  const [error, setError] = useState<string | null>(null)
  const plain = meta.fields.every((f) => BASIC.has(f.name))
  const extra = meta.fields.filter((f) => !BASIC.has(f.name) && f.in_list && f.type !== 'ref')

  const status = useMutation({
    mutationFn: (r: MasterRow) =>
      api<MasterRow>(`/admin/masters/${meta.key}/${r.id}/${r.is_active ? 'deactivate' : 'reactivate'}`, { json: { version: r.version } }),
    onSuccess: () => {
      setError(null)
      return client.invalidateQueries({ queryKey: ['masters'] })
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : String(err)),
  })

  const name = (r: MasterRow) => String(r.values.name ?? '')
  const columns: Column<MasterRow>[] = [
    {
      key: 'value',
      header: 'Value',
      cell: (r) => (
        <NameCell
          name={name(r)}
          sub={r.locked ? '(locked: the system needs it)' : r.values.code ? `Code ${String(r.values.code)}` : undefined}
        />
      ),
    },
    ...extra.map((f) => ({ key: f.name, header: f.label, cell: (r: MasterRow) => cellText(f, r.values[f.name]) })),
    { key: 'used', header: 'Used in', align: 'right', cell: (r) => usedText(r.used_in) ?? 'Not used' },
    { key: 'status', header: 'Status', cell: (r) => (r.is_active ? <Badge tone="teal">Active</Badge> : <Badge tone="grey">Inactive</Badge>) },
    ...(meta.may_manage
      ? [
          {
            key: 'actions',
            header: 'Actions',
            hideHeader: true,
            align: 'right' as const,
            cell: (r: MasterRow) =>
              r.locked ? null : (
                <RowActions>
                  <Button size="sm" aria-label={`${plain ? 'Rename' : 'Edit'} ${name(r)}`} onClick={() => setEditing(r)}>
                    {plain ? 'Rename' : 'Edit'}
                  </Button>
                  <Button
                    size="sm"
                    variant={r.is_active ? 'danger' : 'default'}
                    aria-label={`${r.is_active ? 'Deactivate' : 'Activate'} ${name(r)}`}
                    busy={status.isPending && status.variables?.id === r.id}
                    onClick={() => status.mutate(r)}
                  >
                    {r.is_active ? 'Deactivate' : 'Activate'}
                  </Button>
                </RowActions>
              ),
          },
        ]
      : []),
  ]

  const data = state.rows.data
  const items = data?.items ?? []
  const total = data?.total ?? 0
  return (
    <>
      <FilterBar
        searchLabel={`Search ${meta.title.toLowerCase()}`}
        search={state.search}
        onSearch={state.onSearch}
        chips={state.chips}
        filter={state.status}
        onFilter={state.onFilter}
        shown={data?.total ?? 0}
        unit={['value', 'values']}
      />
      {error ? (
        <div className="px-4 pt-3">
          <Note tone="error">{error}</Note>
        </div>
      ) : null}
      {state.rows.isPending ? (
        <LoadingState label={`Loading ${meta.title.toLowerCase()}…`} />
      ) : state.rows.isError ? (
        <ErrorState message={state.rows.error.message} onRetry={() => void state.rows.refetch()} />
      ) : items.length === 0 ? (
        state.filtered ? (
          <EmptyState title="Nothing matches">Change the search or the filter.</EmptyState>
        ) : (
          <EmptyState title="No values yet">{meta.may_manage ? 'Add the first one below.' : undefined}</EmptyState>
        )
      ) : (
        <>
          <DataTable label={meta.title} rows={items} rowKey={(r) => r.id} muted={(r) => !r.is_active} columns={columns} />
          {total > PAGE_SIZE ? <Pager page={state.page} pageSize={PAGE_SIZE} total={total} onPage={state.setPage} unit={['value', 'values']} /> : null}
        </>
      )}
      {meta.may_manage ? <InlineAdd meta={meta} /> : null}
      <Hint className="px-4 pb-3.5">
        A value is never deleted: deactivate it instead, so old records still show it. Inactive values are not offered on new records.
      </Hint>
      {editing ? (
        <MasterFormDialog
          meta={meta}
          record={editing}
          title={`${plain ? 'Rename' : 'Edit'} · ${name(editing)}`}
          activeToggle={false}
          onClose={() => setEditing(null)}
        />
      ) : null}
    </>
  )
}

/** The footer's "New value" with the other fields the list requires (a GST rate's percent, a bill
 *  category's code), posted with a request id; a server error shows on its field. */
function InlineAdd({ meta }: { meta: MasterMeta }) {
  const client = useQueryClient()
  const required = meta.fields.filter((f) => f.name !== 'name' && f.required)
  const empty = () => Object.fromEntries([['name', ''], ...required.map((f) => [f.name, ''])]) as Record<string, string>
  const [values, setValues] = useState<Record<string, string>>(empty)
  const [requestId, setRequestId] = useState(newRequestId)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)

  const add = useMutation({
    mutationFn: (body: Record<string, string>) => api<MasterRow>(`/admin/masters/${meta.key}`, { json: body, idempotencyKey: requestId }),
    onSuccess: async () => {
      setValues(empty())
      setRequestId(newRequestId())
      await client.invalidateQueries({ queryKey: ['masters'] })
    },
    onError: (err) => {
      if (err instanceof ApiError && err.field && err.field in values) setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    const found: Record<string, string> = {}
    if (!values.name?.trim()) found.name = 'Enter the value'
    for (const f of required) if (!values[f.name]?.trim()) found[f.name] = `Enter the ${f.label.toLowerCase()}`
    setErrors(found)
    if (Object.keys(found).length > 0) return
    add.mutate(Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v.trim()])))
  }
  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }))

  return (
    <CardFoot>
      <form
        noValidate
        aria-label="Add a value"
        className="flex w-full flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        <div className="flex w-full flex-wrap items-start gap-2">
          <TextField
            label="New value"
            hideLabel
            className="min-w-[200px] flex-1"
            placeholder={`New ${meta.title.toLowerCase()}`}
            value={values.name ?? ''}
            onChange={(e) => set('name', e.target.value)}
            error={errors.name}
          />
          {required.map((f) => (
            <TextField
              key={f.name}
              label={f.label}
              hideLabel
              className="w-full md:flex-[0_1_160px]"
              placeholder={f.label}
              inputMode={f.type === 'rate' || f.type === 'money' ? 'decimal' : undefined}
              maxLength={f.max_length ?? undefined}
              value={values[f.name] ?? ''}
              onChange={(e) => set(f.name, e.target.value)}
              error={errors[f.name]}
            />
          ))}
          <Button type="submit" variant="primary" busy={add.isPending}>
            Add
          </Button>
        </div>
      </form>
    </CardFoot>
  )
}
