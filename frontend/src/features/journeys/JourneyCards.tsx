import { useNavigate } from 'react-router'
import { JourneyCard } from '../../components/ui/JourneyCard'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { formatDate } from '../../lib/format'
import { StatusBadge } from './journeyParts'
import { attendedText, journeyTitle, nextText, progressText, type Journey } from './journeysApi'

/** One journey as a card (prototype .journey): treatment and category, status, progress, doctor, dates. */
export function JourneyListCard({ journey: j }: { journey: Journey }) {
  const navigate = useNavigate()
  const p = j.progress
  const closed = j.status === 'completed' || j.status === 'discontinued'
  const lines = [
    p.planned === null ? progressText(p) : null,
    attendedText(p),
    j.doctor,
    `Since ${formatDate(j.start_date)}`,
    p.last_visit ? `Last visit ${formatDate(p.last_visit)}` : null,
    closed && j.closed_at ? `${j.status_label} on ${formatDate(j.closed_at)}` : nextText(j.status, p),
  ].filter(Boolean)
  return (
    <JourneyCard
      label={`Open ${journeyTitle(j)}`}
      title={journeyTitle(j)}
      subtitle={j.treatment ? j.treatment_category : null}
      status={<StatusBadge status={j.status} label={j.status_label} />}
      progress={p.planned !== null ? <ProgressBar name={`${journeyTitle(j)} progress`} value={p.done} max={p.planned} label={progressText(p)} /> : undefined}
      lines={lines}
      onOpen={() => void navigate(`/reception/treatments/${j.id}`)}
    />
  )
}
