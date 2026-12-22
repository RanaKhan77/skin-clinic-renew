import { Badge } from './Misc'

/**
 * The small "Follow-up" marker of an appointment or a visit that was booked from a follow-up
 * (REQ-FUP-006), so planned follow-ups are told apart from other visits. Shows nothing where
 * there is no follow-up.
 */
export function FollowUpMark({ followUpId }: { followUpId: number | null | undefined }) {
  return followUpId ? <Badge tone="blue">Follow-up</Badge> : null
}
