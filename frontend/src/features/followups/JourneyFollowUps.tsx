import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell, SubText } from '../../components/ui/DataTable'
import { Note } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { AddFollowUpDialog } from './AddFollowUpDialog'
import { FollowUpDialogs, type Action } from './FollowUpDialogs'
import { FollowUpActions, LastCall, StatusBadge } from './followUpParts'
import { bookFor, callTarget, closedText, PERMISSION, reopenedText, useJourneyFollowUps, type FollowUp } from './followupsApi'

// The Follow-ups section of the journey view (REQ-FUP-001, 002; Master PRD F-16-T04): the journey's follow-ups with their
// status, the booking or the reason, and, for those who may, the call actions, Reopen and Add follow-up. Doctors and
// procedure staff (followups.create) add one here.

/** What the Status column adds under the badge: the booking, or why it was closed. */
function detail(r: FollowUp) {
  if (r.status === 'booked' && r.appointment) return `${formatDate(r.appointment.local_date)} · ${r.appointment.start}`
  if (r.status === 'closed') return [closedText(r), r.close_reason].filter(Boolean).join(': ') || undefined
  if (r.reopened_at) return [reopenedText(r), r.reopen_reason].filter(Boolean).join(': ')
  return undefined
}

export function JourneyFollowUps({
  journeyId, patientId, patientName, journeyLabel, canAdd,
}: {
  journeyId: number
  patientId: number
  patientName: string | null
  journeyLabel: string
  /** The journey is Active and journeys are switched on: a follow-up can be added. */
  canAdd: boolean
}) {
  const { can } = useAuth()
  const canView = can(PERMISSION.view)
  const canManage = can(PERMISSION.manage)
  const list = useJourneyFollowUps(journeyId, true)
  const [action, setAction] = useState<Action | null>(null)
  const [adding, setAdding] = useState(false)
  const [flash, setFlash] = useState<string | null>(null)
  const done = (text: string) => {
    setAction(null)
    setAdding(false)
    setFlash(text)
  }
  const open = (a: Action) => {
    setFlash(null)
    setAction(a)
  }
  return (
    <Card aria-label="Follow-ups">
      <CardHead
        title="Follow-ups"
        actions={
          canAdd && can(PERMISSION.create) ? (
            <Button
              size="sm"
              onClick={() => {
                setFlash(null)
                setAdding(true)
              }}
            >
              Add follow-up
            </Button>
          ) : undefined
        }
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      {list.isPending ? (
        <LoadingState label="Loading the follow-ups…" />
      ) : list.isError ? (
        <ErrorState title="The follow-ups could not be loaded" message={list.error.message} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <EmptyState title="No follow-ups yet" icon="clock">
          A follow-up appears here when a doctor records one in a consultation, or when one is added.
        </EmptyState>
      ) : (
        <DataTable
          label="Journey follow-ups"
          rows={list.data.items}
          rowKey={(r) => r.id}
          columns={[
            { key: 'for', header: 'For', cell: (r: FollowUp) => <NameCell name={r.purpose ?? 'Follow-up'} sub={r.from ? `from ${r.from}` : undefined} /> },
            { key: 'due', header: 'Due', cell: (r: FollowUp) => formatDate(r.due_on) },
            {
              key: 'status',
              header: 'Status',
              cell: (r: FollowUp) => <SubText narrow text={<StatusBadge status={r.status} />} sub={detail(r) ?? (canView ? <LastCall call={r.last_call} /> : undefined)} />,
            },
            {
              key: 'actions',
              header: 'Actions',
              hideHeader: true,
              align: 'right' as const,
              cell: (r: FollowUp) => (
                <FollowUpActions
                  row={r}
                  canManage={canManage}
                  canBook={canManage && can('appointments.manage')}
                  canCalls={canView}
                  onCall={() => open({ kind: 'call', target: callTarget('follow_up', r.id, r.patient_name) })}
                  onCalls={() => open({ kind: 'calls', target: callTarget('follow_up', r.id, r.patient_name) })}
                  onBook={() => open({ kind: 'book', prefill: bookFor(r) })}
                  onClose={() => open({ kind: 'close', row: r })}
                  onReopen={() => open({ kind: 'reopen', row: r })}
                />
              ),
            },
          ]}
        />
      )}
      {adding ? <AddFollowUpDialog fixed={{ patientId, patientName, journeyId, journeyLabel }} onClose={() => setAdding(false)} onDone={done} /> : null}
      <FollowUpDialogs action={action} rows={list.data?.items} onClose={() => setAction(null)} onDone={done} />
    </Card>
  )
}
