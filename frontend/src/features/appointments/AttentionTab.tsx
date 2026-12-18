import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions } from '../../components/ui/DataTable'
import { Hint } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { formatDate } from '../../lib/format'
import { useAttention, type Appointment } from './appointmentsApi'
import type { AppointmentMode } from './AppointmentDialog'

// Needs attention (PRD #55 req. 4): Scheduled appointments that fall on a clinic holiday or a
// doctor's leave. Nothing is moved or cancelled for the user; each stays until it is rescheduled
// or cancelled, or the holiday or leave is deactivated.

const clashText = (a: Appointment): string =>
  a.clash ? (a.clash.kind === 'holiday' ? `Holiday${a.clash.name ? `: ${a.clash.name}` : ''}` : 'Leave') : ''

export function AttentionTab({ canManage, onOpen }: { canManage: boolean; onOpen: (appointment: Appointment, mode: AppointmentMode) => void }) {
  const list = useAttention()
  if (list.isPending) return <Card><LoadingState label="Loading appointments…" /></Card>
  if (list.isError) return <Card><ErrorState message={list.error.message} onRetry={() => void list.refetch()} /></Card>
  if (list.data.items.length === 0)
    return (
      <Card>
        <EmptyState title="Nothing needs attention" icon="check">
          Appointments that fall on a clinic holiday or a doctor&apos;s leave are listed here.
        </EmptyState>
      </Card>
    )
  return (
    <Card>
      <Hint className="px-[18px] py-3">These appointments fall on a clinic holiday or a doctor&apos;s leave. Nothing is moved or cancelled automatically.</Hint>
      <DataTable
        label="Needs attention"
        rows={list.data.items}
        rowKey={(a) => a.id}
        columns={[
          { key: 'patient', header: 'Patient', cell: (a: Appointment) => <NameCell name={a.patient_name ?? 'Patient'} sub={a.patient_number} /> },
          { key: 'doctor', header: 'Doctor', cell: (a: Appointment) => a.doctor },
          { key: 'when', header: 'When', cell: (a: Appointment) => `${formatDate(a.local_date)} · ${a.start}` },
          { key: 'clash', header: 'Clash', cell: clashText },
          {
            key: 'actions',
            header: 'Actions',
            hideHeader: true,
            align: 'right' as const,
            cell: (a: Appointment) =>
              canManage ? (
                <RowActions>
                  <Button size="sm" aria-label={`Reschedule ${a.patient_name}`} onClick={() => onOpen(a, 'reschedule')}>
                    Reschedule
                  </Button>
                  <Button size="sm" variant="danger" aria-label={`Cancel ${a.patient_name}`} onClick={() => onOpen(a, 'cancel')}>
                    Cancel
                  </Button>
                </RowActions>
              ) : null,
          },
        ]}
      />
    </Card>
  )
}
