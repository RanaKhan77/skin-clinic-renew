import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell } from '../../components/ui/DataTable'
import { DayGrid, type DayGridCell, type DayGridColumn, type DayGridRow } from '../../components/ui/DayGrid'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { STATUS_TONE, statusLabel, type Appointment, type DayView, type Slot } from './appointmentsApi'
import type { BookPrefill } from './BookingDialog'

// Reception › Appointments, Day (prototype PAGES.appointments; PRD #55 req. 20): one column per
// doctor, one row per slot time, a free slot opens the booking dialog and a booking opens the
// appointment dialog. Holidays and leave are blocked cells; a clash is marked "Needs attention".

type Query = { isPending: boolean; isError: boolean; error: Error | null; data: DayView | undefined; refetch: () => unknown }

function cellsOf(
  day: DayView,
  canManage: boolean,
  onBook: (prefill: BookPrefill) => void,
  onOpen: (appointment: Appointment) => void,
) {
  const byId = new Map(day.appointments.map((a) => [a.id, a]))
  const column = (id: string | number) => day.columns.find((c) => c.doctor_id === id)
  return (row: DayGridRow, col: DayGridColumn): DayGridCell[] => {
    const doctor = column(col.key)
    const slot: Slot | undefined = doctor?.slots.find((s) => s.start === row.key)
    if (!doctor || !slot) return []
    // An appointment shows in the slot where it starts; its later slots show as taken.
    const starting = slot.appointment_ids.map((id) => byId.get(id)).filter((a): a is Appointment => a !== undefined && a.start === slot.start)
    if (starting.length > 0)
      return starting.map((a) => ({
        key: a.id,
        kind: 'booked' as const,
        tone: STATUS_TONE[a.status] ?? 'grey',
        label: `Appointment ${a.start}, ${statusLabel(a.status)}${a.patient_name ? `, ${a.patient_name}` : ''}`,
        onSelect: () => onOpen(a),
        children: (
          <>
            <b className="block">{a.patient_name ?? 'Booked'}</b>
            {a.appointment_type ?? ''} · {statusLabel(a.status)}
            {a.overbooked ? ' · Overbooked' : ''}
            {a.follow_up_id ? (
              <span className="block">
                <FollowUpMark followUpId={a.follow_up_id} />
              </span>
            ) : null}
            {a.clash ? <b className="block">Needs attention</b> : null}
          </>
        ),
      }))
    if (slot.state === 'holiday' || slot.state === 'leave')
      return [
        {
          key: `${slot.start}-block`,
          kind: 'blocked',
          label: `${slot.start} blocked: ${slot.state === 'holiday' ? `Holiday${slot.block?.name ? ` ${slot.block.name}` : ''}` : 'Leave'}`,
          children: slot.state === 'holiday' ? (slot.block?.name ?? 'Holiday') : 'Leave',
        },
      ]
    if (slot.state === 'taken' && slot.appointment_ids.length === 0 && (slot.other_branch_ids ?? []).length > 0)
      return [{ key: `${slot.start}-away`, kind: 'blocked', label: `${slot.start} taken at another branch`, children: 'Taken (other branch)' }]
    if (slot.state === 'taken') return [{ key: `${slot.start}-taken`, kind: 'blocked', label: `${slot.start} taken`, children: 'Taken' }]
    if (slot.state === 'past') return [{ key: `${slot.start}-past`, kind: 'past', label: `${slot.start} has passed`, children: 'Past' }]
    const prefill: BookPrefill = { branchId: day.branch_id, doctorId: doctor.doctor_id, date: day.date, time: slot.start }
    return [
      {
        key: `${slot.start}-free`,
        kind: 'free',
        label: canManage ? `Book ${doctor.doctor} at ${slot.start}` : `${slot.start} free`,
        children: canManage ? '+ Book' : 'Free',
        onSelect: canManage ? () => onBook(prefill) : undefined,
      },
    ]
  }
}

export function DayTab({
  query,
  canManage,
  onBook,
  onOpen,
}: {
  query: Query
  canManage: boolean
  onBook: (prefill: BookPrefill) => void
  onOpen: (appointment: Appointment) => void
}) {
  const day = query.data
  if (!day) {
    return query.isError ? (
      <Card>
        <ErrorState message={query.error?.message} onRetry={() => void query.refetch()} />
      </Card>
    ) : (
      <Card>
        <LoadingState label="Loading the day…" />
      </Card>
    )
  }
  const starts = [...new Set(day.columns.flatMap((c) => c.slots.map((s) => s.start)))].sort()
  const rows: DayGridRow[] = starts.map((s) => ({ key: s, label: s }))
  const columns: DayGridColumn[] = day.columns.map((c) => ({ key: c.doctor_id, title: c.doctor }))
  return (
    <>
      {day.holiday ? <Note tone="info">Clinic holiday: {day.holiday.name}. No new bookings today.</Note> : null}
      <Card>
        {query.isError ? <Note tone="error">{query.error?.message}</Note> : null}
        {columns.length === 0 ? (
          <EmptyState title="No doctor works on this day" icon="cal">
            Doctors appear here on the days of their weekly timing at this branch.
          </EmptyState>
        ) : (
          <DayGrid label="Day view" columns={columns} rows={rows} cells={cellsOf(day, canManage, onBook, onOpen)} />
        )}
      </Card>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="teal">Scheduled</Badge>
        <Badge tone="amber">Arrived</Badge>
        <Badge tone="rose">Missed</Badge>
        <Badge tone="grey">Blocked</Badge>
        <Hint>Missed appears at the cut-off set in Settings.</Hint>
      </div>
      {day.cancelled.length > 0 ? (
        <Card>
          <CardHead title="Cancelled on this day" />
          <DataTable
            label="Cancelled appointments"
            rows={day.cancelled}
            rowKey={(a) => a.id}
            columns={[
              { key: 'time', header: 'Time', cell: (a: Appointment) => a.start },
              { key: 'patient', header: 'Patient', cell: (a: Appointment) => <NameCell name={a.patient_name ?? 'Patient'} sub={a.patient_number} /> },
              { key: 'doctor', header: 'Doctor', cell: (a: Appointment) => a.doctor },
              { key: 'type', header: 'Type', cell: (a: Appointment) => a.appointment_type },
            ]}
          />
        </Card>
      ) : null}
    </>
  )
}
