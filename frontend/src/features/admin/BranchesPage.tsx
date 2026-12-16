import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { Badge, Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { matchesSearch } from '../../lib/search'
import { KIND_LABEL, keys, useBranches, useBranchOptions, type AdminBranch } from './adminApi'
import { BranchForm } from './BranchForm'
import { DepartmentList } from './DepartmentList'
import { LicenceWarning } from './LicenceWarning'

// Admin › Branches and locations (F-02-T05; PRD req. 1-3, 12, 14; prototype "Branches &
// locations"). Outside locations are offered only while locations.outside_enabled is on (the
// server refuses them otherwise). Add and edit show only with admin.branches.manage (inv#3).

type Open = { kind: 'form'; branch: AdminBranch | null } | { kind: 'departments'; branch: AdminBranch } | null

export function BranchesPage() {
  const { can } = useAuth()
  const canManage = can('admin.branches.manage')
  const branches = useBranches()
  const options = useBranchOptions()
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [open, setOpen] = useState<Open>(null)
  const [flash, setFlash] = useState<string | null>(null)

  const all = branches.data ?? []
  const outsideEnabled = options.data?.outside_enabled ?? false
  const shown = all.filter(
    (b) =>
      (filter === 'all' || (filter === 'off' ? !b.is_active : b.kind === filter)) &&
      matchesSearch(search, b.code, b.name, b.address),
  )

  const saved = async (text: string) => {
    setOpen(null)
    setFlash(text)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.branches }),
      queryClient.invalidateQueries({ queryKey: keys.licence }),
    ])
  }

  return (
    <>
      <PageHeader
        title="Branches and locations"
        description={
          outsideEnabled
            ? 'Branches run the full clinic; outside locations record visiting consultations'
            : 'Each branch runs the full clinic: billing, stock and records'
        }
        actions={
          canManage ? (
            <Button variant="primary" icon="plus" onClick={() => setOpen({ kind: 'form', branch: null })}>
              Add location
            </Button>
          ) : null
        }
      />
      <LicenceWarning />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      <Card>
        {branches.isPending ? (
          <LoadingState label="Loading branches…" />
        ) : branches.isError ? (
          <ErrorState message={branches.error.message} onRetry={() => void branches.refetch()} />
        ) : all.length === 0 ? (
          <EmptyState title="No branches yet" icon="pin">
            Branches you add appear here.
          </EmptyState>
        ) : (
          <>
            <FilterBar
              searchLabel="Search locations"
              search={search}
              onSearch={setSearch}
              chips={[
                { value: 'all', label: 'All', count: all.length },
                { value: 'clinic', label: 'Branches', count: all.filter((b) => b.kind === 'clinic').length },
                ...(outsideEnabled
                  ? [
                      {
                        value: 'outside_location',
                        label: 'Outside locations',
                        count: all.filter((b) => b.kind === 'outside_location').length,
                      },
                    ]
                  : []),
                { value: 'off', label: 'Inactive', count: all.filter((b) => !b.is_active).length },
              ]}
              filter={filter}
              onFilter={setFilter}
              shown={shown.length}
              unit={['location', 'locations']}
            />
            <DataTable
              label="Branches and locations"
              rows={shown}
              rowKey={(b) => b.id}
              muted={(b) => !b.is_active}
              empty={<EmptyState title="Nothing matches">Change the search or the filter.</EmptyState>}
              columns={[
                {
                  key: 'name',
                  header: 'Name',
                  cell: (b) => <NameCell name={b.name} sub={[b.code, b.address].filter(Boolean).join(' · ')} />,
                },
                { key: 'kind', header: 'Kind', cell: (b) => KIND_LABEL[b.kind] ?? b.kind },
                { key: 'gstin', header: 'GSTIN', cell: (b) => b.gstin || '—' },
                { key: 'phone', header: 'Phone', cell: (b) => b.phone || '—' },
                {
                  key: 'status',
                  header: 'Status',
                  cell: (b) => (b.is_active ? <Badge tone="teal">Active</Badge> : <Badge tone="grey">Inactive</Badge>),
                },
                {
                  key: 'actions',
                  header: 'Actions',
                  hideHeader: true,
                  align: 'right',
                  cell: (b) => (
                    <RowActions>
                      <Button size="sm" aria-label={`Departments of ${b.name}`} onClick={() => setOpen({ kind: 'departments', branch: b })}>
                        Departments
                      </Button>
                      {canManage ? (
                        <Button size="sm" aria-label={`Edit ${b.name}`} onClick={() => setOpen({ kind: 'form', branch: b })}>
                          Edit
                        </Button>
                      ) : null}
                    </RowActions>
                  ),
                },
              ]}
            />
          </>
        )}
      </Card>

      {open?.kind === 'form' ? (
        <BranchForm
          branch={open.branch}
          kinds={options.data?.kinds ?? ['clinic']}
          onClose={() => setOpen(null)}
          onSaved={(b) => void saved(open.branch ? `${b.name} saved.` : `${b.name} added.`)}
        />
      ) : null}
      {open?.kind === 'departments' ? (
        <DepartmentList branch={open.branch} canManage={canManage} onClose={() => setOpen(null)} />
      ) : null}
    </>
  )
}
