import { Link } from 'react-router'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { formatDate } from '../../lib/format'
import { errorText, followUpText, useJourneyConsultations, type JourneyConsultation } from './consultationsApi'

/** The Consultations section of the journey view (PRD #78 req. 5; AC-CON-03): each consultation that covers the journey,
 *  newest first, with only the items tagged to this journey. Shown with consultations.view. */
export function JourneyConsultations({ journeyId }: { journeyId: number }) {
  const found = useJourneyConsultations(journeyId, true)
  return (
    <Card aria-label="Consultations">
      <CardHead title="Consultations" />
      {found.isPending ? (
        <LoadingState label="Loading the consultations…" />
      ) : found.isError ? (
        <ErrorState title="The consultations could not be loaded" message={errorText(found.error)} onRetry={() => void found.refetch()} />
      ) : found.data.items.length === 0 ? (
        <EmptyState title="No consultations yet" icon="file">
          A consultation appears here once a doctor has submitted one that covers this journey.
        </EmptyState>
      ) : (
        <CardBody>
          <ul className="m-0 flex list-none flex-col gap-4 p-0">
            {found.data.items.map((c) => (
              <ConsultationItem key={c.id} consultation={c} />
            ))}
          </ul>
        </CardBody>
      )}
    </Card>
  )
}

function ConsultationItem({ consultation: c }: { consultation: JourneyConsultation }) {
  const lines: [string, string[]][] = [
    ['Diagnosis', c.diagnoses.map((d) => [d.keyword, d.text].filter(Boolean).join(' · '))],
    ['Procedures', c.procedures.map((p) => [p.procedure, p.instructions, p.planned_sessions ? `${p.planned_sessions} ${p.planned_sessions === 1 ? 'session' : 'sessions'}` : null].filter(Boolean).join(' · '))],
    ['Medicines', c.prescription_lines.map((l) => [l.medicine, l.dosage, l.days ? `${l.days} days` : null].filter(Boolean).join(' · '))],
    ['Investigations', c.investigations.map((i) => [i.investigation, i.remarks].filter(Boolean).join(' · '))],
    ['Follow-up', c.follow_up ? [followUpText(c.follow_up, formatDate)] : []],
  ]
  return (
    <li className="flex flex-col gap-1">
      <span className="flex flex-wrap items-center gap-2">
        <Link to={`/doctor/consultations/${c.id}`} aria-label={`Open consultation of ${formatDate(c.consulted_on)}`}>
          {formatDate(c.consulted_on)}
        </Link>
        <Hint>{`${c.doctor ?? 'Unknown doctor'} · version ${c.number}`}</Hint>
      </span>
      {lines
        .filter(([, items]) => items.length > 0)
        .map(([label, items]) => (
          <span key={label}>
            <b>{label}</b>: {items.join('; ')}
          </span>
        ))}
    </li>
  )
}
