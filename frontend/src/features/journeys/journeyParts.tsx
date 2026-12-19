import { Badge, Hint } from '../../components/ui/Misc'
import { attendedText, STATUS_TONE, type JourneyStatus, type Progress } from './journeysApi'

export const StatusBadge = ({ status, label }: { status: JourneyStatus; label: string }) => <Badge tone={STATUS_TONE[status]}>{label}</Badge>

/** What is awaiting completion, as a muted line (null when nothing is). */
export const AwaitingLine = ({ progress }: { progress: Progress }) => {
  const text = attendedText(progress)
  return text ? <Hint>{text}</Hint> : null
}
