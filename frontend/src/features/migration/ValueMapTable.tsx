import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { DataTable, RowActions, SubText } from '../../components/ui/DataTable'
import { Badge } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { migrationKeys, useValueMaps, type ValueMapItem, type ValueMapList } from './migrationApi'

// One tab of the value maps (F-05-T4; PRD #36 req. 7 and 10; REQ-MD-005): each old value the source
// kept as free text, how many rows carry it, and the value it becomes. Saving sends the version the
// row was loaded with; a stale version shows the server's message and reloads the list.

const NOT_A_VALUE = 'not-a-value'
const NONE = ''

// A list that must be mapped (bill number series, role templates) offers no "not a value"; an entry
// left so before the rule still needs a value.
const leftOut = (item: ValueMapItem, allowed: boolean) => item.not_a_value && allowed
const choiceOf = (item: ValueMapItem, allowed: boolean) =>
  leftOut(item, allowed) ? NOT_A_VALUE : item.target_id === null ? NONE : String(item.target_id)

function status(item: ValueMapItem, allowed: boolean) {
  if (item.target_id === null && !leftOut(item, allowed)) return <Badge tone="amber">Needs a value</Badge>
  if (item.reviewed) return <Badge tone="green">Reviewed</Badge>
  if (item.proposed_by === 'created') return <Badge tone="teal">Built from the old value</Badge>
  return <Badge tone="blue">Proposed</Badge>
}

export function ValueMapTable({ kind, canChange }: { kind: string; canChange: boolean }) {
  const maps = useValueMaps(kind)
  if (maps.isPending) return <LoadingState label="Loading value map…" />
  if (maps.isError) return <ErrorState message={maps.error.message} onRetry={() => void maps.refetch()} />
  if (maps.data.items.length === 0) {
    return (
      <EmptyState title="No old values found">The current application holds no values for this list.</EmptyState>
    )
  }
  return <Rows list={maps.data} canChange={canChange} />
}

function Rows({ list, canChange }: { list: ValueMapList; canChange: boolean }) {
  const allowed = list.not_a_value_allowed
  const chosen = (item: ValueMapItem) => choiceOf(item, allowed)
  const client = useQueryClient()
  const [draft, setDraft] = useState<Record<number, string>>({})
  const [errors, setErrors] = useState<Record<number, string>>({})

  const save = useMutation({
    mutationFn: ({ item, choice }: { item: ValueMapItem; choice: string }) =>
      api<ValueMapItem>(`/admin/migration/value-maps/${item.id}`, {
        method: 'PATCH',
        json: choice === NOT_A_VALUE ? { not_a_value: true, version: item.version } : { target_id: Number(choice), version: item.version },
      }),
    onSuccess: (_, { item }) => {
      setDraft((d) => {
        const rest = { ...d }
        delete rest[item.id]
        return rest
      })
      setErrors((e) => {
        const rest = { ...e }
        delete rest[item.id]
        return rest
      })
      void client.invalidateQueries({ queryKey: migrationKeys.maps(list.kind) })
      void client.invalidateQueries({ queryKey: migrationKeys.review })
    },
    onError: (err, { item }) => {
      setErrors((e) => ({ ...e, [item.id]: err instanceof ApiError ? err.message : String(err) }))
      if (err instanceof ApiError && err.status === 409) void client.invalidateQueries({ queryKey: migrationKeys.maps(list.kind) })
    },
  })

  const options = (item: ValueMapItem) => [
    { value: NONE, label: 'Choose a value…' },
    ...list.targets.map((t) => ({ value: String(t.id), label: t.name })),
    ...(allowed ? [{ value: NOT_A_VALUE, label: 'Not a value (leave out)' }] : []),
    // A value that is no longer offered (made inactive) stays visible as it is until changed.
    ...(item.target_id !== null && !list.targets.some((t) => t.id === item.target_id)
      ? [{ value: String(item.target_id), label: `${item.target_name ?? 'Inactive value'} (inactive)` }]
      : []),
  ]

  return (
    <DataTable
      label={`${list.title} value map`}
      rows={list.items}
      rowKey={(i) => i.id}
      columns={[
        { key: 'old', header: 'Old value', cell: (i) => <SubText text={i.old_value === '' ? '(empty)' : i.old_value} sub={i.source} /> },
        { key: 'rows', header: 'Rows in the current application', align: 'right', cell: (i) => i.row_count },
        {
          key: 'new',
          header: 'Becomes',
          cell: (i) =>
            canChange ? (
              <Select
                label={`Value for ${i.old_value === '' ? 'the empty value' : i.old_value}`}
                hideLabel
                value={draft[i.id] ?? chosen(i)}
                error={errors[i.id]}
                onChange={(e) => setDraft((d) => ({ ...d, [i.id]: e.target.value }))}
                options={options(i)}
              />
            ) : (
              (leftOut(i, allowed) ? 'Not a value (left out)' : (i.target_name ?? 'Needs a value'))
            ),
        },
        { key: 'status', header: 'Status', cell: (i) => status(i, allowed) },
        ...(canChange
          ? [
              {
                key: 'actions',
                header: 'Actions',
                hideHeader: true,
                align: 'right' as const,
                cell: (i: ValueMapItem) => {
                  const choice = draft[i.id] ?? chosen(i)
                  return (
                    <RowActions>
                      <Button
                        size="sm"
                        aria-label={`Save ${i.old_value === '' ? 'the empty value' : i.old_value}`}
                        disabled={choice === NONE || choice === chosen(i)}
                        busy={save.isPending && save.variables?.item.id === i.id}
                        onClick={() => save.mutate({ item: i, choice })}
                      >
                        Save
                      </Button>
                    </RowActions>
                  )
                },
              },
            ]
          : []),
      ]}
    />
  )
}
