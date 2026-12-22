import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell } from '../../components/ui/DataTable'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useArrived, type ArrivedItem } from './appointmentsApi'

// Arrived today (PRD #55 req. 14; AC-APT-02): who arrived, per doctor, read only. The full
// Doctor › Queue is F-09's and reads the same visits.

export function ArrivedTab() {
  const arrived = useArrived()
  if (arrived.isPending) return <Card><LoadingState label="Loading who has arrived…" /></Card>
  if (arrived.isError) return <Card><ErrorState message={arrived.error.message} onRetry={() => void arrived.refetch()} /></Card>
  const groups = new Map<string, ArrivedItem[]>()
  for (const item of arrived.data.items) groups.set(item.doctor ?? 'Doctor', [...(groups.get(item.doctor ?? 'Doctor') ?? []), item])
  if (groups.size === 0)
    return (
      <Card>
        <EmptyState title="No one has arrived yet today" icon="users">
          Patients show here as soon as they are marked arrived.
        </EmptyState>
      </Card>
    )
  return (
    <>
      {[...groups].map(([doctor, items]) => (
        <Card key={doctor}>
          <CardHead title={doctor} />
          <DataTable
            label={`Arrived today · ${doctor}`}
            rows={items}
            rowKey={(a) => a.id}
            columns={[
              { key: 'time', header: 'Arrived', cell: (a: ArrivedItem) => a.arrival_time },
              { key: 'patient', header: 'Patient', cell: (a: ArrivedItem) => <NameCell name={a.patient_name ?? 'Patient'} sub={a.patient_number} /> },
              { key: 'op', header: 'OP number', cell: (a: ArrivedItem) => a.visit_number },
              {
                key: 'type',
                header: 'Type',
                cell: (a: ArrivedItem) => (
                  <span className="flex flex-wrap items-center gap-2">
                    {a.appointment_type}
                    <FollowUpMark followUpId={a.follow_up_id} />
                  </span>
                ),
              },
            ]}
          />
        </Card>
      ))}
    </>
  )
}
