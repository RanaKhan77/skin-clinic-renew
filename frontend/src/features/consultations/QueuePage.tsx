import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell, type Column } from '../../components/ui/DataTable'
import { Badge, Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatCard } from '../../components/ui/StatCard'
import { api } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { errorText, keys, useQueue, type LaterRow, type Queue, type QueueRow } from './consultationsApi'

// Doctor › My patients (PRD #78 req. 1; REQ-CON-001; prototype PAGES.queue): today's visits of the signed-in doctor at
// the active branch in arrival order, in sections by status, with Later today read-only. The server decides who is in the
// queue and what status each has; the screen shows it and starts or opens the consultation.

export function QueuePage() {
  const queue = useQueue()
  if (queue.isPending) return <LoadingState label="Loading your patients…" />
  if (queue.isError) return <ErrorState message={errorText(queue.error)} onRetry={() => void queue.refetch()} />
  return <QueueView queue={queue.data} />
}

function QueueView({ queue }: { queue: Queue }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const request = useRequestId()
  const [refusal, setRefusal] = useState<string | null>(null)
  const [starting, setStarting] = useState<number | null>(null)
  const start = useMutation({
    mutationFn: (visitId: number) => {
      const body = { visit_id: visitId }
      return api<{ consultation: { id: number } }>('/consultations', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: async (result) => {
      request.forget()
      await client.invalidateQueries({ queryKey: keys.all })
      void navigate(`/doctor/consultations/${result.consultation.id}`)
    },
    onError: (err) => setRefusal(errorText(err)),
    onSettled: () => setStarting(null),
  })
  const c = queue.counts
  const open = (id: number) => void navigate(`/doctor/consultations/${id}`)

  if (queue.linked_doctor === null) {
    return (
      <div className="flex flex-col gap-[18px]">
        <PageHeader title="My patients" />
        <Note tone="info">
          Your user is not linked to a doctor record, so there is no queue to show. An administrator links it in Admin › Masters › Doctors.
        </Note>
      </div>
    )
  }

  const common: Column<QueueRow>[] = [
    { key: 'time', header: 'Arrived', cell: (r) => r.arrival_time },
    {
      key: 'patient',
      header: 'Patient',
      cell: (r) => <NameCell name={r.full_name} sub={`${r.patient_number} · ${r.visit_number}`} />,
    },
    { key: 'journeys', header: 'Treatment journeys', cell: (r) => (r.journeys.length === 0 ? '—' : r.journeys.map((j) => j.label).join(', ')) },
    {
      key: 'status',
      header: 'Status',
      cell: (r) => (
        <span className="flex flex-wrap items-center gap-1.5">
          {r.status === 'waiting' ? (
            <Badge tone="amber">{`Waiting ${r.waiting_minutes ?? 0} min`}</Badge>
          ) : r.status === 'in_consultation' ? (
            <Badge tone="blue">In consultation</Badge>
          ) : (
            <Badge tone="green">Done</Badge>
          )}
          {r.status !== 'done' && !r.assessment_done ? <Badge tone="rose">Assessment not done</Badge> : null}
        </span>
      ),
    },
  ]
  const action = (label: string, run: (r: QueueRow) => void, variant: 'primary' | 'default', busyId?: number | null): Column<QueueRow> => ({
    key: 'action',
    header: 'Action',
    hideHeader: true,
    align: 'right',
    cell: (r) => (
      <Button size="sm" variant={variant} busy={busyId === r.visit_id} onClick={() => run(r)}>
        {label}
      </Button>
    ),
  })
  const rows = (status: QueueRow['status']) => queue.items.filter((r) => r.status === status)

  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader title="My patients" description={`${c.waiting} waiting · ${c.in_consultation} in consultation · ${c.done} seen today · ${c.later_today} later today`} />
      <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Waiting" value={c.waiting} note={c.longest_wait !== null ? `Longest ${c.longest_wait} min` : undefined} tone="amber" />
        <StatCard label="In consultation" value={c.in_consultation} tone="blue" />
        <StatCard label="Seen today" value={c.done} tone="green" />
        <StatCard label="Later today" value={c.later_today} />
      </div>
      {refusal ? <Note tone="error">{refusal}</Note> : null}
      <Section title="Waiting" empty={<EmptyState title="No one waiting" icon="clock">Patients show here when reception opens their visit.</EmptyState>} count={rows('waiting').length}>
        <DataTable
          label="Waiting"
          rows={rows('waiting')}
          rowKey={(r) => r.visit_id}
          columns={[
            ...common,
            action('Start consultation', (r) => { setRefusal(null); setStarting(r.visit_id); start.mutate(r.visit_id) }, 'primary', starting),
          ]}
        />
      </Section>
      <Section title="In consultation" empty={<EmptyState title="No consultation in progress" icon="file" />} count={rows('in_consultation').length}>
        <DataTable label="In consultation" rows={rows('in_consultation')} rowKey={(r) => r.visit_id} columns={[...common, action('Continue', (r) => r.consultation_id !== null && open(r.consultation_id), 'default')]} />
      </Section>
      <Section title="Seen today" empty={<EmptyState title="No one seen yet" icon="check" />} count={rows('done').length}>
        <DataTable label="Seen today" rows={rows('done')} rowKey={(r) => r.visit_id} columns={[...common, action('Open', (r) => r.consultation_id !== null && open(r.consultation_id), 'default')]} />
      </Section>
      <Section title="Later today" empty={<EmptyState title="No one booked for later today" icon="cal" />} count={queue.later_today.length}>
        <DataTable
          label="Later today"
          rows={queue.later_today}
          rowKey={(r: LaterRow) => r.appointment_id}
          columns={[
            { key: 'time', header: 'Booked for', cell: (r: LaterRow) => r.time },
            { key: 'patient', header: 'Patient', cell: (r: LaterRow) => <NameCell name={r.full_name} sub={r.patient_number} /> },
            { key: 'journey', header: 'Treatment journey', cell: (r: LaterRow) => r.journey ?? '—' },
            { key: 'status', header: 'Status', cell: () => <Badge>Not arrived</Badge> },
          ]}
        />
      </Section>
    </div>
  )
}

/** One section of the queue: a card named by its title, with its table or its empty state. */
function Section({ title, count, empty, children }: { title: string; count: number; empty: ReactNode; children: ReactNode }) {
  return (
    <Card aria-label={title}>
      <CardHead title={title} actions={<Badge tone="grey">{String(count)}</Badge>} />
      {count === 0 ? empty : children}
    </Card>
  )
}
