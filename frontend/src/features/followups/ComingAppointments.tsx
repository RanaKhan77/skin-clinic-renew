import { DataTable } from '../../components/ui/DataTable'
import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { formatDate } from '../../lib/format'
import { useComing, type ComingAppointment } from './followupsApi'

/**
 * The patient's coming appointments across all their active treatments (REQ-FUP-004, AC-FUP-03), so reception sees
 * what is already booked before booking more. Without appointments.view the server returns none: the empty state shows.
 */
export function ComingAppointments({ patientId }: { patientId: number }) {
  const coming = useComing(patientId)
  return (
    <section aria-label="Coming appointments" className="flex flex-col gap-1.5">
      <h3>Coming appointments</h3>
      {coming.isPending ? (
        <LoadingState label="Loading the coming appointments…" />
      ) : coming.isError ? (
        <ErrorState title="The coming appointments could not be loaded" message={coming.error.message} onRetry={() => void coming.refetch()} />
      ) : coming.data.items.length === 0 ? (
        <EmptyState title="No coming appointments" icon="cal" />
      ) : (
        <DataTable
          label="Coming appointments"
          rows={coming.data.items}
          rowKey={(a) => a.id}
          columns={[
            { key: 'date', header: 'Date', cell: (a: ComingAppointment) => formatDate(a.local_date) },
            { key: 'time', header: 'Time', cell: (a: ComingAppointment) => a.start },
            { key: 'doctor', header: 'Doctor', cell: (a: ComingAppointment) => a.doctor },
            { key: 'type', header: 'Type', cell: (a: ComingAppointment) => a.appointment_type ?? 'Appointment' },
            { key: 'journey', header: 'Treatment', cell: (a: ComingAppointment) => a.journey?.label ?? '—' },
            { key: 'mark', header: 'From a follow-up', cell: (a: ComingAppointment) => <FollowUpMark followUpId={a.follow_up_id} /> },
          ]}
        />
      )}
    </section>
  )
}
