import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, RowActions } from '../../components/ui/DataTable'
import { Badge } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { errorText, keys, useApptOptions, useHolidays, useLeave, type Appointment, type Holiday, type Leave } from './appointmentsApi'
import { ClashDialog, HolidayDialog, LeaveDialog, type Saved } from './ScheduleDialogs'

// Holidays and leave (PRD #55 req. 2 to 4, 20): clinic holidays of the branch and doctors' leave.
// Added, edited, deactivated and reactivated, never deleted (inv#5). A save over booked days lists
// the clashes in a dialog and changes none of them.

type Editing = { kind: 'holiday'; row: Holiday | null } | { kind: 'leave'; row: Leave | null } | null

const leaveWhen = (l: Leave): string => {
  const days = l.date_to === l.date_from ? formatDate(l.date_from) : `${formatDate(l.date_from)} to ${formatDate(l.date_to)}`
  return l.from_time && l.to_time ? `${days} · ${l.from_time} to ${l.to_time}` : days
}

export function ScheduleTab({ canSchedule, onDone }: { canSchedule: boolean; onDone: (text: string) => void }) {
  const queryClient = useQueryClient()
  const holidays = useHolidays()
  const leave = useLeave()
  const options = useApptOptions()
  const [editing, setEditing] = useState<Editing>(null)
  const [clashes, setClashes] = useState<Appointment[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const after = (text: string, found: Appointment[]) => {
    setEditing(null)
    onDone(text)
    if (found.length > 0) setClashes(found)
  }
  const toggle = useMutation({
    mutationFn: (what: { path: string; version: number; text: string }) =>
      api<Saved<Record<string, unknown>>>(what.path, { json: { version: what.version } }).then((out) => ({ out, text: what.text })),
    onSuccess: ({ out, text }) => {
      void queryClient.invalidateQueries({ queryKey: keys.all })
      after(text, out.clashes)
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : errorText(err)),
  })
  const doctors = options.data?.branches.find((b) => b.id === options.data?.active_branch_id)?.doctors ?? []

  return (
    <>
      <Card>
        <CardHead title="Clinic holidays" actions={canSchedule ? <Button size="sm" variant="primary" onClick={() => setEditing({ kind: 'holiday', row: null })}>Add holiday</Button> : undefined} />
        {error ? <ErrorState title="That change was not saved" message={error} /> : null}
        {holidays.isPending ? (
          <LoadingState label="Loading holidays…" />
        ) : holidays.isError ? (
          <ErrorState message={holidays.error.message} onRetry={() => void holidays.refetch()} />
        ) : holidays.data.items.length === 0 ? (
          <EmptyState title="No clinic holidays" icon="cal">
            A holiday blocks new bookings for every doctor at this branch on its date.
          </EmptyState>
        ) : (
          <DataTable
            label="Clinic holidays"
            rows={holidays.data.items}
            rowKey={(h) => h.id}
            muted={(h) => !h.is_active}
            columns={[
              { key: 'date', header: 'Date', cell: (h: Holiday) => formatDate(h.holiday_date) },
              { key: 'name', header: 'Name', cell: (h: Holiday) => h.name },
              { key: 'status', header: 'Status', cell: (h: Holiday) => <Badge tone={h.is_active ? 'green' : 'grey'}>{h.is_active ? 'Active' : 'Inactive'}</Badge> },
              {
                key: 'actions',
                header: 'Actions',
                hideHeader: true,
                align: 'right' as const,
                cell: (h: Holiday) =>
                  canSchedule ? (
                    <RowActions>
                      <Button size="sm" aria-label={`Edit ${h.name}`} onClick={() => setEditing({ kind: 'holiday', row: h })}>
                        Edit
                      </Button>
                      <Button
                        size="sm"
                        variant={h.is_active ? 'danger' : 'default'}
                        aria-label={`${h.is_active ? 'Deactivate' : 'Reactivate'} ${h.name}`}
                        onClick={() => {
                          setError(null)
                          toggle.mutate({
                            path: `/appointments/holidays/${h.id}/${h.is_active ? 'deactivate' : 'reactivate'}`,
                            version: h.version,
                            text: `Holiday ${h.name} ${h.is_active ? 'deactivated' : 'reactivated'}.`,
                          })
                        }}
                      >
                        {h.is_active ? 'Deactivate' : 'Reactivate'}
                      </Button>
                    </RowActions>
                  ) : null,
              },
            ]}
          />
        )}
      </Card>
      <Card>
        <CardHead title="Doctors' leave" actions={canSchedule ? <Button size="sm" variant="primary" onClick={() => setEditing({ kind: 'leave', row: null })}>Add leave</Button> : undefined} />
        {leave.isPending ? (
          <LoadingState label="Loading leave…" />
        ) : leave.isError ? (
          <ErrorState message={leave.error.message} onRetry={() => void leave.refetch()} />
        ) : leave.data.items.length === 0 ? (
          <EmptyState title="No doctors' leave" icon="cal">
            Leave blocks new bookings for that doctor, for whole days or part of a day.
          </EmptyState>
        ) : (
          <DataTable
            label="Doctors' leave"
            rows={leave.data.items}
            rowKey={(l) => l.id}
            muted={(l) => !l.is_active}
            columns={[
              { key: 'doctor', header: 'Doctor', cell: (l: Leave) => l.doctor },
              { key: 'when', header: 'When', cell: leaveWhen },
              { key: 'reason', header: 'Reason', cell: (l: Leave) => l.reason },
              { key: 'status', header: 'Status', cell: (l: Leave) => <Badge tone={l.is_active ? 'green' : 'grey'}>{l.is_active ? 'Active' : 'Inactive'}</Badge> },
              {
                key: 'actions',
                header: 'Actions',
                hideHeader: true,
                align: 'right' as const,
                cell: (l: Leave) =>
                  canSchedule ? (
                    <RowActions>
                      <Button size="sm" aria-label={`Edit leave of ${l.doctor}`} onClick={() => setEditing({ kind: 'leave', row: l })}>
                        Edit
                      </Button>
                      <Button
                        size="sm"
                        variant={l.is_active ? 'danger' : 'default'}
                        aria-label={`${l.is_active ? 'Deactivate' : 'Reactivate'} leave of ${l.doctor}`}
                        onClick={() => {
                          setError(null)
                          toggle.mutate({
                            path: `/appointments/leave/${l.id}/${l.is_active ? 'deactivate' : 'reactivate'}`,
                            version: l.version,
                            text: `Leave for ${l.doctor} ${l.is_active ? 'deactivated' : 'reactivated'}.`,
                          })
                        }}
                      >
                        {l.is_active ? 'Deactivate' : 'Reactivate'}
                      </Button>
                    </RowActions>
                  ) : null,
              },
            ]}
          />
        )}
      </Card>
      {editing?.kind === 'holiday' ? (
        <HolidayDialog holiday={editing.row} onClose={() => setEditing(null)} onSaved={(out) => after(`Holiday ${out.holiday.name} saved.`, out.clashes)} />
      ) : null}
      {editing?.kind === 'leave' ? (
        <LeaveDialog leave={editing.row} doctors={doctors} onClose={() => setEditing(null)} onSaved={(out) => after(`Leave for ${out.leave.doctor} saved.`, out.clashes)} />
      ) : null}
      {clashes ? <ClashDialog clashes={clashes} onClose={() => setClashes(null)} /> : null}
    </>
  )
}
