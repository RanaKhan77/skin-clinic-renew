import { useState } from 'react'
import { Link } from 'react-router'
import { Card, CardBody } from '../../components/ui/Card'
import { DataTable, NameCell, SubText } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { Hint, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { useDebounced } from '../reception/receptionApi'
import { AwaitingLine, StatusBadge } from './journeyParts'
import {
  journeyTitle, nextText, PERMISSION, progressText, useJourneyOptions, useJourneySearch,
  type JourneyRow, type JourneyStatus,
} from './journeysApi'

// Reception › Treatments (PRD #62 req. 13; REQ-TRT-005): the journeys the user may see at their branches,
// one status at a time, with filters for category and doctor and a patient search. A user without
// journeys.view_all sees only their own journeys, so the doctor filter is fixed.

export function TreatmentsPage() {
  const { can } = useAuth()
  const options = useJourneyOptions()
  const ownOnly = !can(PERMISSION.viewAll)
  const [status, setStatus] = useState<JourneyStatus>('active')
  const [category, setCategory] = useState('')
  const [doctor, setDoctor] = useState('')
  const [text, setText] = useState('')
  const [page, setPage] = useState(1)
  const q = useDebounced(text.trim())
  const search = useJourneySearch({
    status,
    category: category ? Number(category) : null,
    doctor: !ownOnly && doctor ? Number(doctor) : null,
    q,
    page,
  })
  const change = (apply: () => void) => {
    apply()
    setPage(1)
  }
  const chips = (options.data?.statuses ?? []).map((s) => ({ value: s.value, label: s.label, count: search.data?.counts[s.value] }))
  return (
    <>
      <PageHeader title="Treatments" description="Treatment journeys at your branches. Open one to see its sessions, notes and timeline." />
      <Card>
        <CardBody className="grid gap-3 md:grid-cols-2">
          <Select
            label="Category"
            value={category}
            onChange={(e) => change(() => setCategory(e.target.value))}
            options={[{ value: '', label: 'All categories' }, ...(options.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name }))]}
          />
          <Select
            label="Doctor"
            value={ownOnly ? String(options.data?.doctor_id ?? '') : doctor}
            disabled={ownOnly}
            hint={ownOnly ? 'Your own journeys only.' : undefined}
            onChange={(e) => change(() => setDoctor(e.target.value))}
            options={[...(ownOnly ? [] : [{ value: '', label: 'All doctors' }]), ...(options.data?.doctors ?? []).map((d) => ({ value: d.id, label: d.name }))]}
          />
        </CardBody>
        <FilterBar
          searchLabel="Patient name, number or mobile"
          search={text}
          onSearch={(v) => change(() => setText(v))}
          chips={chips}
          filter={status}
          onFilter={(v) => change(() => setStatus(v as JourneyStatus))}
          shown={search.data?.items.length ?? 0}
          unit={['journey', 'journeys']}
        />
        {search.isPending ? (
          <LoadingState label="Loading the journeys…" />
        ) : search.isError ? (
          <ErrorState title="The journeys could not be loaded" message={search.error.message} onRetry={() => void search.refetch()} />
        ) : search.data.items.length === 0 ? (
          <EmptyState title="No journeys here" icon="list">
            Nothing matches this status and these filters.
          </EmptyState>
        ) : (
          <>
            <DataTable
              label="Treatments"
              rows={search.data.items}
              rowKey={(j) => j.id}
              columns={[
                { key: 'patient', header: 'Patient', cell: (j: JourneyRow) => <NameCell name={j.patient_name ?? 'Patient'} sub={j.patient_number} /> },
                {
                  key: 'treatment',
                  header: 'Treatment',
                  cell: (j: JourneyRow) => <SubText text={<Link to={`/reception/treatments/${j.id}`}>{journeyTitle(j)}</Link>} sub={j.treatment ? j.treatment_category : null} />,
                },
                { key: 'doctor', header: 'Doctor', cell: (j: JourneyRow) => j.doctor },
                { key: 'status', header: 'Status', cell: (j: JourneyRow) => <StatusBadge status={j.status} label={j.status_label} /> },
                {
                  key: 'progress',
                  header: 'Progress',
                  cell: (j: JourneyRow) =>
                    j.progress.planned !== null ? (
                      <div className="min-w-[120px]">
                        <ProgressBar name={`${journeyTitle(j)} progress`} value={j.progress.done} max={j.progress.planned} label={progressText(j.progress)} />
                        <AwaitingLine progress={j.progress} />
                      </div>
                    ) : (
                      <>
                        {progressText(j.progress)}
                        <AwaitingLine progress={j.progress} />
                      </>
                    ),
                },
                { key: 'last', header: 'Last visit', cell: (j: JourneyRow) => (j.progress.last_visit ? formatDate(j.progress.last_visit) : <Hint>None</Hint>) },
                {
                  key: 'next',
                  header: 'Next visit',
                  cell: (j: JourneyRow) =>
                    j.progress.next_date ? nextText(j.status, j.progress).replace(/^Next /, '') : j.status === 'active' ? 'Not booked' : '—',
                },
              ]}
            />
            {search.data.total > search.data.page_size ? (
              <Pager page={page} pageSize={search.data.page_size} total={search.data.total} onPage={setPage} unit={['journey', 'journeys']} />
            ) : null}
          </>
        )}
      </Card>
    </>
  )
}
