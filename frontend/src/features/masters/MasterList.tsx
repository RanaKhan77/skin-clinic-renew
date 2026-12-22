import { useQueries, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { DataTable, NameCell, RowActions, SubText, type Column } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { Badge, Hint } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { DoctorForm } from './DoctorForm'
import { useListState } from './listState'
import { MasterFormDialog } from './MasterForm'
import {
  cellText,
  displayOf,
  formTitle,
  masterKeys,
  money,
  nounOf,
  PAGE_SIZE,
  plainNumber,
  useCatalogue,
  useNames,
  usedCount,
  usedText,
  type DoctorBranches,
  type MasterMeta,
  type MasterRecord,
  type MasterRow,
  type Rates,
} from './mastersApi'
import { TreatmentForm } from './TreatmentForm'

// A rich master (doctor, procedure, medicine, supplier, referral agent, corporate discount, …):
// a list with search and status filter and an edit form. Procedures, doctors and corporate
// discounts take the prototype's columns; the others show the fields the catalogue marks for the
// list. Deactivation is the form's Active box, as in the prototype.

const statusBadge = (r: MasterRow) => (r.is_active ? <Badge tone="teal">Active</Badge> : <Badge tone="grey">Inactive</Badge>)
const usedCell = (r: MasterRow) => usedText(r.used_in) ?? 'Not used'

export function RichList({ meta, adding, onAdded }: { meta: MasterMeta; adding: boolean; onAdded: () => void }) {
  const state = useListState(meta)
  const [editing, setEditing] = useState<MasterRow | null>(null)
  const data = state.rows.data
  const items = data?.items ?? []
  const name = (r: MasterRow) => displayOf(meta, r.values)
  const editColumn: Column<MasterRow>[] = [
    {
      key: 'edit',
      header: 'Actions',
      hideHeader: true,
      align: 'right',
      cell: (r) => (
        <RowActions>
          <Button size="sm" aria-label={`${meta.may_manage ? 'Edit' : 'View'} ${name(r)}`} onClick={() => setEditing(r)}>
            {meta.may_manage ? 'Edit' : 'View'}
          </Button>
        </RowActions>
      ),
    },
  ]
  const columns = [...useColumns(meta, items), ...editColumn]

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
        unit={['entry', 'entries']}
      />
      {state.rows.isPending ? (
        <LoadingState label={`Loading ${meta.title.toLowerCase()}…`} />
      ) : state.rows.isError ? (
        <ErrorState message={state.rows.error.message} onRetry={() => void state.rows.refetch()} />
      ) : items.length === 0 ? (
        state.filtered ? (
          <EmptyState title="Nothing matches">Change the search or the filter.</EmptyState>
        ) : (
          <EmptyState title="No entries yet">{meta.may_manage ? `Add the first ${nounOf(meta.key)} with the button above.` : undefined}</EmptyState>
        )
      ) : (
        <>
          <DataTable label={meta.title} rows={items} rowKey={(r) => r.id} muted={(r) => !r.is_active} columns={columns} />
          {data && data.total > PAGE_SIZE ? <Pager page={state.page} pageSize={PAGE_SIZE} total={data.total} onPage={state.setPage} unit={['entry', 'entries']} /> : null}
        </>
      )}
      {meta.key === 'treatments' ? (
        <Hint className="px-4 py-3">A rate change applies to new bills only; saved bills keep their rate.</Hint>
      ) : null}
      {adding ? <RecordDialog meta={meta} record={null} onClose={onAdded} /> : null}
      {editing ? <EditDialog meta={meta} row={editing} onClose={() => setEditing(null)} /> : null}
    </>
  )
}

/** The columns of a master's list: the prototype's for procedures, doctors and corporate discounts,
 *  else the catalogue's list fields. */
function useColumns(meta: MasterMeta, items: MasterRow[]): Column<MasterRow>[] {
  const catalogue = useCatalogue().data ?? []
  const refKeys = meta.fields.filter((f) => f.type === 'ref' && f.ref).map((f) => f.ref!)
  const names = useNames(refKeys, catalogue)
  const rates = useQueries({
    queries: (meta.key === 'treatments' ? items : []).map((r) => ({
      queryKey: masterKeys.rates(r.id),
      queryFn: () => api<Rates>(`/admin/masters/treatments/${r.id}/rates`),
    })),
  })
  const branches = useQueries({
    queries: (meta.key === 'doctors' ? items : []).map((r) => ({
      queryKey: masterKeys.doctorBranches(r.id),
      queryFn: () => api<DoctorBranches>(`/admin/masters/doctors/${r.id}/branches`),
    })),
  })
  const { user } = useAuth()
  const departments = useDepartmentNames(meta.key === 'doctors')
  const refName = (key: string, id: unknown) => (id === null || id === undefined ? '—' : (names[key]?.[Number(id)] ?? '—'))
  const v = (r: MasterRow, name: string) => r.values[name]

  if (meta.key === 'treatments') {
    return [
      { key: 'name', header: 'Procedure', cell: (r) => <NameCell name={String(v(r, 'name'))} sub={refName('treatment-categories', v(r, 'treatment_category_id'))} /> },
      {
        key: 'rate',
        header: 'Rate',
        align: 'right',
        cell: (r) => {
          const i = items.indexOf(r)
          const current = rates[i]?.data?.current
          const rate = rates[i]?.isPending ? '…' : current ? money(current.amount) : 'No rate'
          return <SubText narrow text={rate} sub={refName('tax-rates', v(r, 'tax_rate_id'))} />
        },
      },
      {
        key: 'duration',
        header: 'Duration',
        cell: (r) => {
          const sessions = Number(v(r, 'default_sessions') ?? 1)
          return <SubText narrow text={v(r, 'duration_minutes') ? `${String(v(r, 'duration_minutes'))} min` : '—'} sub={`${sessions} session${sessions === 1 ? '' : 's'}`} />
        },
      },
      { key: 'room', header: 'Room', cell: (r) => String(v(r, 'room') ?? '—') },
      {
        key: 'payment',
        header: 'Payment',
        cell: (r) => {
          const pay = v(r, 'payment_before_queue')
          const months = v(r, 'package_validity_months')
          return (
            <SubText
              narrow
              text={pay === true ? 'Pay first' : pay === false ? 'Bill after' : 'As the setting'}
              sub={months ? `package valid ${String(months)} months` : undefined}
            />
          )
        },
      },
      {
        key: 'status',
        header: 'Status',
        cell: (r) => {
          const n = usedCount(r.used_in)
          return <SubText narrow text={statusBadge(r)} sub={n ? `used ${n} time${n === 1 ? '' : 's'}` : 'not used yet'} />
        },
      },
    ]
  }
  if (meta.key === 'doctors') {
    const code = (id: number) => user?.branches.find((b) => b.id === id)?.code ?? `#${id}`
    return [
      { key: 'name', header: 'Doctor', cell: (r) => <NameCell name={String(v(r, 'name'))} sub={(v(r, 'qualification') as string | null) ?? undefined} /> },
      { key: 'department', header: 'Department', cell: (r) => (v(r, 'department_id') ? (departments[Number(v(r, 'department_id'))] ?? '—') : '—') },
      { key: 'registration', header: 'Registration', cell: (r) => String(v(r, 'registration_number') ?? '—') },
      { key: 'fee', header: 'Fee', align: 'right', cell: (r) => money(v(r, 'consultation_fee')) },
      { key: 'slot', header: 'Slot', align: 'right', cell: (r) => (v(r, 'slot_minutes') ? `${String(v(r, 'slot_minutes'))} min` : 'As the setting') },
      {
        key: 'branches',
        header: 'Consults at',
        cell: (r) => {
          const ids = branches[items.indexOf(r)]?.data?.branch_ids
          return ids === undefined ? '…' : ids.length === 0 ? '—' : ids.map(code).join(', ')
        },
      },
      { key: 'status', header: 'Status', cell: statusBadge },
    ]
  }
  if (meta.key === 'corporate-discounts') {
    return [
      { key: 'name', header: 'Scheme', cell: (r) => <NameCell name={String(v(r, 'name'))} /> },
      { key: 'percent', header: 'Discount', align: 'right', cell: (r) => `${plainNumber(v(r, 'percent'))}%` },
      { key: 'used', header: 'Used in', align: 'right', cell: usedCell },
      { key: 'status', header: 'Status', cell: statusBadge },
    ]
  }
  const shown = meta.fields.filter((f) => f.in_list && f.type !== 'file')
  const first = shown.find((f) => f.name === 'name' || f.name === 'label') ?? shown[0]
  return [
    ...(first ? [{ key: first.name, header: first.label, cell: (r: MasterRow) => <NameCell name={String(v(r, first.name) ?? '')} /> }] : []),
    ...shown
      .filter((f) => f !== first)
      .map(
        (f): Column<MasterRow> => ({
          key: f.name,
          header: f.label,
          align: f.type === 'money' ? 'right' : 'left',
          cell: (r) =>
            f.type === 'ref' ? refName(f.ref ?? '', v(r, f.name)) : f.type === 'money' ? money(v(r, f.name)) : cellText(f, v(r, f.name)),
        }),
      ),
    { key: 'used', header: 'Used in', align: 'right', cell: usedCell },
    { key: 'status', header: 'Status', cell: statusBadge },
  ]
}

/** F-02's department names of the user's branches, when the user may list them. */
function useDepartmentNames(enabled: boolean): Record<number, string> {
  const { can, user } = useAuth()
  const results = useQueries({
    queries: (user?.branches ?? []).map((b) => ({
      queryKey: ['admin', 'departments', b.id],
      queryFn: () => api<{ id: number; name: string }[]>(`/admin/branches/${b.id}/departments`),
      enabled: enabled && can('admin.branches.view'),
    })),
  })
  return Object.fromEntries(results.flatMap((r) => (r.data ?? []).map((d) => [d.id, d.name])))
}

/** Edit: the record is read again (its references are named even when inactive), then the form. */
function EditDialog({ meta, row, onClose }: { meta: MasterMeta; row: MasterRow; onClose: () => void }) {
  const record = useQuery({
    queryKey: masterKeys.record(meta.key, row.id),
    queryFn: () => api<MasterRecord>(`/admin/masters/${meta.key}/${row.id}`),
    staleTime: 0,
    gcTime: 0,
  })
  const title = formTitle(meta, displayOf(meta, row.values))
  if (record.isPending || record.isError) {
    return (
      <SidePanel title={title} onClose={onClose} wide footer={<PanelCancel>Close</PanelCancel>}>
        {record.isPending ? (
          <LoadingState label="Loading…" />
        ) : (
          <ErrorState message={record.error.message} onRetry={() => void record.refetch()} />
        )}
      </SidePanel>
    )
  }
  return <RecordDialog meta={meta} record={record.data} onClose={onClose} />
}

/** The form for one record: the doctor and treatment forms carry their child rows. */
function RecordDialog({ meta, record, onClose }: { meta: MasterMeta; record: MasterRecord | null; onClose: () => void }) {
  if (meta.key === 'doctors') return <DoctorForm meta={meta} record={record} onClose={onClose} />
  if (meta.key === 'treatments') return <TreatmentForm meta={meta} record={record} onClose={onClose} />
  return <MasterFormDialog meta={meta} record={record} title={formTitle(meta, record ? displayOf(meta, record.values) : null)} onClose={onClose} />
}
