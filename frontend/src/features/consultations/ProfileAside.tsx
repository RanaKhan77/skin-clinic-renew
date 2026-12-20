import { useState } from 'react'
import { Link } from 'react-router'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Detail, DetailList } from '../../components/ui/Detail'
import { Pager } from '../../components/ui/Pager'
import { Badge, Hint } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { AssessmentSection } from '../assessments/AssessmentSection'
import { PERMISSION as ASSESSMENT } from '../assessments/assessmentsApi'
import { JourneyListCard } from '../journeys/JourneyCards'
import { journeyTitle, PERMISSION as JOURNEY, usePatientJourneys } from '../journeys/journeysApi'
import type { PatientDetails } from '../reception/receptionApi'
import { errorText, STATUS_LABEL, useEarlierConsultations } from './consultationsApi'

/** The profile beside the consultation (PRD #78 req. 2; REQ-CON-002, D-06): the patient, the intake assessment of the
 *  visit or "Assessment not done" with Fill assessment, the patient's journeys and the earlier consultations. Each part is
 *  composed from an existing read, so a part the user may not read is left out. */
export function ProfileAside({ patient, consultedOn }: { patient: PatientDetails; consultedOn: string }) {
  const { can } = useAuth()
  const journeys = usePatientJourneys(patient.id, can(JOURNEY.view))
  return (
    <aside className="flex flex-col gap-3.5">
      <Card aria-label="Patient">
        <CardHead title="Patient" />
        <CardBody>
          <DetailList>
            <Detail label="Patient number">{patient.patient_number}</Detail>
            <Detail label="Age and sex">{[patient.age === null ? null : `${patient.age} years`, patient.gender].filter(Boolean).join(' · ')}</Detail>
            <Detail label="Mobile">{patient.mobile}</Detail>
            <Detail label="Consultation date">{formatDate(consultedOn)}</Detail>
          </DetailList>
        </CardBody>
      </Card>
      {can(ASSESSMENT.view) ? (
        <Card>
          <CardBody>
            <AssessmentSection patientId={patient.id} />
          </CardBody>
        </Card>
      ) : null}
      {can(JOURNEY.view) ? (
        <Card aria-label="Treatments">
          <CardHead title="Treatments" />
          <CardBody className="flex flex-col gap-2.5">
            {journeys.isPending ? (
              <LoadingState label="Loading the treatments…" />
            ) : journeys.isError ? (
              <ErrorState title="The treatments could not be loaded" message={errorText(journeys.error)} onRetry={() => void journeys.refetch()} />
            ) : journeys.data.items.length === 0 ? (
              <EmptyState title="No treatment journeys yet" icon="list" />
            ) : (
              journeys.data.items.map((j) => <JourneyListCard key={j.id} journey={j} />)
            )}
          </CardBody>
        </Card>
      ) : null}
      <Earlier patientId={patient.id} journeys={journeys.data?.items.map((j) => ({ id: j.id, label: journeyTitle(j) })) ?? []} />
    </aside>
  )
}

/** The patient's earlier consultations at the user's branches, newest first, with a journey filter (decision 4). */
function Earlier({ patientId, journeys }: { patientId: number; journeys: { id: number; label: string }[] }) {
  const [journey, setJourney] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const earlier = useEarlierConsultations(patientId, journey, true, page)
  return (
    <Card aria-label="Previous consultations">
      <CardHead title="Previous consultations" />
      <CardBody className="flex flex-col gap-2.5">
        {journeys.length > 0 ? (
          <Select
            label="Filter by journey"
            value={journey === null ? '' : String(journey)}
            onChange={(e) => {
              setJourney(e.target.value === '' ? null : Number(e.target.value))
              setPage(1)
            }}
            options={[{ value: '', label: 'All journeys' }, ...journeys.map((j) => ({ value: String(j.id), label: j.label }))]}
          />
        ) : null}
        {earlier.isPending ? (
          <LoadingState label="Loading the earlier consultations…" />
        ) : earlier.isError ? (
          <ErrorState title="The earlier consultations could not be loaded" message={errorText(earlier.error)} onRetry={() => void earlier.refetch()} />
        ) : earlier.data.items.length === 0 ? (
          <EmptyState title="No earlier consultations" icon="file" />
        ) : (
          <>
            <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
              {earlier.data.items.map((c) => (
                <li key={c.id} className="flex flex-col gap-0.5">
                  <span className="flex flex-wrap items-center gap-2">
                    <Link to={`/doctor/consultations/${c.id}`} aria-label={`Open consultation of ${formatDate(c.consulted_on)}`}>
                      {formatDate(c.consulted_on)}
                    </Link>
                    {c.status === 'reopened' ? <Badge tone="amber">{STATUS_LABEL[c.status]}</Badge> : null}
                  </span>
                  <Hint>{[c.doctor, c.journeys.map((j) => j.label).filter(Boolean).join(', ')].filter(Boolean).join(' · ')}</Hint>
                  {c.diagnoses.length > 0 ? <span>{c.diagnoses.filter(Boolean).join(', ')}</span> : null}
                </li>
              ))}
            </ul>
            {earlier.data.total > earlier.data.page_size ? (
              <Pager page={page} pageSize={earlier.data.page_size} total={earlier.data.total} onPage={setPage} unit={['consultation', 'consultations']} />
            ) : null}
          </>
        )}
      </CardBody>
    </Card>
  )
}
