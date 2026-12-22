import { Button } from '../../components/ui/Button'
import { RowActions } from '../../components/ui/DataTable'
import { Badge, Hint } from '../../components/ui/Misc'
import { lastCallText, STATUS_LABEL, STATUS_TONE, who, type Call, type FollowUp } from './followupsApi'

// Parts shared by the Follow-ups lists and the journey page: the status badge, the last call as text,
// and the row's action buttons (prototype: Log call, Book; F-16 adds Close, Reopen and the call history).


export const StatusBadge = ({ status }: { status: FollowUp['status'] }) => <Badge tone={STATUS_TONE[status]}>{STATUS_LABEL[status]}</Badge>


export const LastCall = ({ call }: { call: Call | null }) => (call ? <>{lastCallText(call)}</> : <Hint>No call yet</Hint>)

/** The buttons of an open follow-up or a closed one, as far as the user's rights go (the server checks again). */
export function FollowUpActions({
  row,
  canManage,
  canBook,
  canCalls,
  onCall,
  onCalls,
  onBook,
  onClose,
  onReopen,
}: {
  row: FollowUp
  canManage: boolean
  canBook: boolean
  /** The call history needs followups.view. */
  canCalls: boolean
  onCall: () => void
  onCalls: () => void
  onBook: () => void
  onClose: () => void
  /** Left out where the list has no closed rows (the open lists). */
  onReopen?: () => void
}) {
  const name = who(row.patient_name)
  const open = row.status === 'due' || row.status === 'overdue'
  return (
    <RowActions>
      {canManage && open ? (
        <>
          <Button size="sm" aria-label={`Log call ${name}`} onClick={onCall}>
            Log call
          </Button>
          {canBook && row.patient_id !== null ? (
            <Button size="sm" variant="primary" aria-label={`Book ${name}`} onClick={onBook}>
              Book
            </Button>
          ) : null}
          <Button size="sm" aria-label={`Close ${name}`} onClick={onClose}>
            Close
          </Button>
        </>
      ) : null}
      {canManage && onReopen && row.status === 'closed' ? (
        <Button size="sm" aria-label={`Reopen ${name}`} onClick={onReopen}>
          Reopen
        </Button>
      ) : null}
      {canCalls ? (
        <Button size="sm" variant="ghost" aria-label={`Calls ${name}`} onClick={onCalls}>
          Calls
        </Button>
      ) : null}
    </RowActions>
  )
}
