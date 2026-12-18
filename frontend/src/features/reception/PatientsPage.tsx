import { useState } from 'react'
import { useNavigate } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions, SubText } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { Badge, Hint, Note, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { ReceptionDialogs, type DialogState } from './ReceptionDialogs'
import {
  PERMISSION, refOf, useDebounced, usePatientSearch, useReceptionOptions,
  type PatientRow, type SearchFilter,
} from './receptionApi'

// Reception › Patients (prototype page "patients"; PRD #44 req. 10, 11): the patient list with
// search and filters, patient edit, close as duplicate and reopen. Closed duplicates are listed
// only under their own filter.

const FILTERS: { value: SearchFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'new_30_days', label: 'New in 30 days' },
  { value: 'closed', label: 'Duplicates closed' },
]

export function PatientsPage() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const canManage = can(PERMISSION.manage)
  const options = useReceptionOptions()
  const canClose = can(PERMISSION.close)
  const closeOn = options.data?.close_duplicates === true
  const [text, setText] = useState('')
  const [filter, setFilter] = useState<SearchFilter>('all')
  const [page, setPage] = useState(1)
  const [dialog, setDialog] = useState<DialogState>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const q = useDebounced(text.trim())
  const search = usePatientSearch(q, filter, page)

  const columns = [
    {
      key: 'patient',
      header: 'Patient',
      cell: (p: PatientRow) => <NameCell name={p.full_name} sub={[p.patient_number, p.mobile].filter(Boolean).join(' · ')} />,
    },
    { key: 'age', header: 'Age · gender', cell: (p: PatientRow) => [p.age, p.gender].filter((v) => v !== null && v !== '').join(' ') || '—' },
    { key: 'registered', header: 'Registered', cell: (p: PatientRow) => formatDate(p.registered_at) },
    {
      key: 'last',
      header: 'Last visit',
      cell: (p: PatientRow) =>
        p.last_visit ? <SubText narrow text={formatDate(p.last_visit.visited_at)} sub={p.last_visit.doctor} /> : <Hint>None</Hint>,
    },
    {
      key: 'status',
      header: 'Status',
      cell: (p: PatientRow) =>
        isClosed(p) ? (
          <SubText
            narrow
            text={<Badge tone="grey">Duplicate</Badge>}
            sub={p.closed_into ? `kept as ${p.closed_into.patient_number}` : 'Closed as a duplicate of a record you cannot open here'}
          />
        ) : (
          <Badge tone="teal">Active</Badge>
        ),
    },
    {
      key: 'actions',
      header: 'Actions',
      hideHeader: true,
      align: 'right' as const,
      cell: (p: PatientRow) => {
        const ref = refOf(p)
        const closed = isClosed(p)
        return (
          <RowActions>
            <Button size="sm" aria-label={`Details of ${p.full_name}`} onClick={() => setDialog({ kind: 'details', patient: ref })}>
              Details
            </Button>
            {canManage && !closed ? (
              <Button size="sm" aria-label={`Edit ${p.full_name}`} onClick={() => setDialog({ kind: 'edit', patient: ref })}>
                Edit
              </Button>
            ) : null}
            {canClose && closeOn && !closed ? (
              <Button size="sm" variant="danger" aria-label={`Close ${p.full_name} as duplicate`} onClick={() => setDialog({ kind: 'close', patient: ref })}>
                Close as duplicate
              </Button>
            ) : null}
            {canClose && closed ? (
              <Button size="sm" aria-label={`Reopen ${p.full_name}`} onClick={() => setDialog({ kind: 'reopen', patient: ref })}>
                Reopen
              </Button>
            ) : null}
          </RowActions>
        )
      },
    },
  ]
  // The closed filter lists only closed records; the server leaves the kept patient out of a
  // closed record whose branch this user cannot see.
  function isClosed(p: PatientRow) {
    return filter === 'closed' || p.closed_into !== null
  }

  return (
    <>
      <PageHeader
        title="Patients"
        description="Everyone registered at this branch · open details to see visits"
        actions={
          canManage ? (
            <Button variant="primary" icon="plus" onClick={() => void navigate('/reception/register')}>
              Register patient
            </Button>
          ) : null
        }
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      <Card>
        <FilterBar
          searchLabel="Search name, mobile or patient ID"
          search={text}
          onSearch={(v) => {
            setText(v)
            setPage(1)
          }}
          chips={FILTERS.map((f) => ({ ...f, count: f.value === filter ? search.data?.total : undefined }))}
          filter={filter}
          onFilter={(v) => {
            setFilter(v as SearchFilter)
            setPage(1)
          }}
          shown={search.data?.total ?? 0}
          unit={['patient', 'patients']}
        />
        {search.isPending ? (
          <LoadingState label="Loading patients…" />
        ) : search.isError ? (
          <ErrorState message={search.error.message} onRetry={() => void search.refetch()} />
        ) : search.data.total === 0 ? (
          <EmptyState title="No patients found" icon="users">
            {q || filter !== 'all' ? 'Change the search or the filter.' : 'Patients you register appear here.'}
          </EmptyState>
        ) : (
          <>
            <DataTable label="Patients" rows={search.data.items} rowKey={(p) => p.id} muted={isClosed} columns={columns} />
            {search.data.total > search.data.page_size ? (
              <Pager page={page} pageSize={search.data.page_size} total={search.data.total} onPage={setPage} unit={['patient', 'patients']} />
            ) : null}
          </>
        )}
      </Card>
      <ReceptionDialogs state={dialog} setState={setDialog} onDone={setFlash} />
    </>
  )
}
