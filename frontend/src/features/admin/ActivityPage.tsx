import { useState, type FormEvent } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardFoot } from '../../components/ui/Card'
import { DataTable, SubText } from '../../components/ui/DataTable'
import { Badge, Note, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { ValueChanges } from '../../components/ui/ValueChanges'
import { formatDateTime } from '../../lib/format'
import { NO_FILTERS, useActivity, useActivityOptions, type ActivityFilters, type ActivityRow } from './activityApi'

// Admin › Activity history (F-21-T02; REQ-AUD-002, AC-NTF-02, BR-NTF-060; prototype "Activity
// history"). Read-only: a search of the audit log by date range, type, user, record and branch,
// with the values before and after a change. Needs audit.view; the server checks it on every call.

export function ActivityPage() {
  const options = useActivityOptions()
  const [draft, setDraft] = useState<ActivityFilters>(NO_FILTERS)
  const [applied, setApplied] = useState<ActivityFilters>(NO_FILTERS)
  const [page, setPage] = useState(1)
  const [openRows, setOpenRows] = useState<Set<number>>(new Set())
  const result = useActivity(applied, page)

  const set = (key: keyof ActivityFilters) => (e: { target: { value: string } }) =>
    setDraft((d) => ({ ...d, [key]: e.target.value }))
  const search = (e: FormEvent) => {
    e.preventDefault()
    setApplied(draft)
    setPage(1)
  }
  const clear = () => {
    setDraft(NO_FILTERS)
    setApplied(NO_FILTERS)
    setPage(1)
  }
  const toggle = (id: number) =>
    setOpenRows((s) => {
      const next = new Set(s)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  const opts = options.data
  const rows = result.data?.items ?? []

  return (
    <>
      <PageHeader title="Activity history" description="Every change, by whom and when. Records cannot be edited." />
      <Card>
        <form onSubmit={search} aria-label="Search the activity">
          <div className="grid gap-3 px-4 pt-4 pb-3 md:grid-cols-3 xl:grid-cols-4">
            <TextField label="From" type="date" value={draft.date_from} onChange={set('date_from')} />
            <TextField label="To" type="date" value={draft.date_to} onChange={set('date_to')} />
            <Select
              label="Activity type"
              value={draft.type}
              onChange={set('type')}
              options={[{ value: '', label: 'All types' }, ...(opts?.types ?? []).map((t) => ({ value: t.code, label: t.label }))]}
            />
            <Select
              label="User"
              value={draft.user_id}
              onChange={set('user_id')}
              options={[{ value: '', label: 'All users' }, ...(opts?.users ?? []).map((u) => ({ value: u.id, label: u.full_name }))]}
            />
            <Select
              label="Record type"
              value={draft.table}
              onChange={set('table')}
              options={[{ value: '', label: 'Any record' }, ...(opts?.tables ?? []).map((t) => ({ value: t.code, label: t.label }))]}
            />
            <TextField label="Record number" inputMode="numeric" value={draft.record_id} onChange={set('record_id')} />
            <Select
              label="Branch"
              value={draft.branch_id}
              onChange={set('branch_id')}
              options={[
                { value: '', label: 'All branches' },
                ...(opts?.branches ?? []).map((b) => ({ value: b.id, label: `${b.code} · ${b.name}` })),
              ]}
            />
          </div>
          {options.isError ? (
            <div className="px-4 pb-3">
              <Note tone="error">The filter choices could not be loaded. {options.error.message}</Note>
            </div>
          ) : null}
          <CardFoot>
            <Button onClick={clear}>Clear filters</Button>
            <Button type="submit" variant="primary" icon="search">
              Search
            </Button>
          </CardFoot>
        </form>
        {result.isPending ? (
          <LoadingState label="Loading activity…" />
        ) : result.isError ? (
          <ErrorState message={result.error.message} onRetry={() => void result.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState title="No matching activity" icon="shield">
            Change the filters, or clear them to see everything.
          </EmptyState>
        ) : (
          <>
            <DataTable
              label="Activity"
              rows={rows}
              rowKey={(r) => r.id}
              detail={(r) =>
                openRows.has(r.id) ? (
                  <ValueChanges label={`Values before and after: ${r.description}`} before={r.before} after={r.after} />
                ) : null
              }
              columns={[
                { key: 'when', header: 'When', cell: (r) => <span className="whitespace-nowrap">{formatDateTime(r.occurred_at)}</span> },
                { key: 'user', header: 'User', cell: (r) => r.user_name ?? 'System' },
                { key: 'branch', header: 'Branch', cell: (r) => r.branch_code ?? 'No branch' },
                { key: 'type', header: 'Activity', cell: (r) => <Badge tone={tone(r)}>{r.type_label}</Badge> },
                { key: 'record', header: 'Record', cell: (r) => r.record_label ?? '—' },
                {
                  key: 'description',
                  header: 'Description',
                  cell: (r) => <SubText text={r.description} sub={r.reason} />,
                },
                {
                  key: 'values',
                  header: 'Values',
                  hideHeader: true,
                  align: 'right',
                  cell: (r) =>
                    r.before || r.after ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-expanded={openRows.has(r.id)}
                        aria-label={`Show values: ${r.description}`}
                        onClick={() => toggle(r.id)}
                      >
                        {openRows.has(r.id) ? 'Hide values' : 'Values'}
                      </Button>
                    ) : null,
                },
              ]}
            />
            <Pager page={result.data.page} pageSize={result.data.page_size} total={result.data.total} onPage={setPage} />
          </>
        )}
      </Card>
    </>
  )
}

/** One meaning per colour: removals rose, refusals and failures amber, the rest grey. */
function tone(r: ActivityRow) {
  if (r.action === 'delete' || r.action === 'deactivate') return 'rose' as const
  if (r.action.includes('failed') || r.action.includes('refused') || r.action === 'account_locked') return 'amber' as const
  if (r.action === 'insert' || r.action === 'reactivate') return 'green' as const
  return 'grey' as const
}
