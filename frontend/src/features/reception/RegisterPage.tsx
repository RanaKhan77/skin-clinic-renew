import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions, SubText } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { NewPatientCard } from './NewPatientForm'
import { PatientSummary } from './PatientSummary'
import { ReceptionDialogs, type DialogState } from './ReceptionDialogs'
import { PERMISSION, refOf, useDebounced, usePatientSearch, type PatientRef, type PatientRow } from './receptionApi'

// Reception › Register / search (prototype page "register"; PRD #44 req. 1, 2, 7, 9, 11): search
// first so the same person is not registered twice, the details and past visits of a result, and
// the New patient form with the possible duplicates and the visit that opens on save.

export function RegisterPage() {
  const { can } = useAuth()
  const canManage = can(PERMISSION.manage)
  const [text, setText] = useState('')
  const q = useDebounced(text.trim())
  const search = usePatientSearch(q, 'all', 1)
  const [selected, setSelected] = useState<PatientRef | null>(null)
  const [dialog, setDialog] = useState<DialogState>(null)
  const [flash, setFlash] = useState<string | null>(null)

  const columns = [
    {
      key: 'patient',
      header: 'Patient',
      cell: (p: PatientRow) => <NameCell name={p.full_name} sub={[p.patient_number, p.mobile].filter(Boolean).join(' · ')} />,
    },
    { key: 'age', header: 'Age · gender', cell: (p: PatientRow) => [p.age, p.gender].filter((v) => v !== null && v !== '').join(' ') || '—' },
    {
      key: 'last',
      header: 'Last visit',
      cell: (p: PatientRow) =>
        p.last_visit ? <SubText narrow text={formatDate(p.last_visit.visited_at)} sub={p.last_visit.doctor} /> : <Hint>No visit yet</Hint>,
    },
    {
      key: 'actions',
      header: 'Actions',
      hideHeader: true,
      align: 'right' as const,
      cell: (p: PatientRow) => (
        <RowActions>
          <Button size="sm" aria-label={`Details of ${p.full_name}`} onClick={() => setSelected(refOf(p))}>
            Details
          </Button>
          {canManage ? (
            <Button size="sm" variant="primary" aria-label={`New visit for ${p.full_name}`} onClick={() => setDialog({ kind: 'visit', patient: refOf(p) })}>
              New visit
            </Button>
          ) : null}
        </RowActions>
      ),
    },
  ]

  return (
    <>
      <PageHeader title="Register or find a patient" description="Search first, so the same person is not registered twice." />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      <div className={`grid items-start gap-[18px] ${canManage ? 'xl:grid-cols-2' : ''}`}>
        <div className="flex min-w-0 flex-col gap-[18px]">
          <Card>
            <FilterBar
              searchLabel="Name, mobile or patient ID"
              search={text}
              onSearch={setText}
              shown={search.data?.total ?? 0}
              unit={['patient', 'patients']}
            />
            {search.isPending ? (
              <LoadingState label="Loading patients…" />
            ) : search.isError ? (
              <ErrorState message={search.error.message} onRetry={() => void search.refetch()} />
            ) : search.data.items.length === 0 ? (
              <EmptyState title="No match" icon="search">
                {canManage ? 'Register them on the right.' : 'Check the spelling, or search by mobile or patient number.'}
              </EmptyState>
            ) : (
              <>
                <DataTable label="Search results" rows={search.data.items} rowKey={(p) => p.id} columns={columns} />
                <Hint className="px-[18px] py-3">{q ? `${search.data.total} found` : 'Recently seen patients'}</Hint>
              </>
            )}
          </Card>
          {selected ? (
            <Card aria-labelledby="patient-panel-title">
              <CardHead
                id="patient-panel-title"
                title="Patient details"
                actions={
                  <Button size="sm" variant="ghost" onClick={() => setSelected(null)}>
                    Hide
                  </Button>
                }
              />
              <div className="p-[18px]">
                <h3 className="mb-3">
                  {selected.full_name} · {selected.patient_number}
                </h3>
                <PatientSummary key={selected.id} patientId={selected.id} onOpen={setDialog} />
              </div>
            </Card>
          ) : null}
        </div>
        {canManage ? (
          <NewPatientCard
            onRegistered={(slip) => {
              setFlash(`Patient ${slip.patient_number} saved and visit ${slip.visit_number} opened.`)
              setDialog({ kind: 'slip', slip })
            }}
            onDetails={setSelected}
            onVisit={(patient) => setDialog({ kind: 'visit', patient })}
          />
        ) : null}
      </div>
      <ReceptionDialogs state={dialog} setState={setDialog} onDone={setFlash} />
    </>
  )
}
