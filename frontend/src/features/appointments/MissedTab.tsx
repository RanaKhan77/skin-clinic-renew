import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { useRequestId } from '../reception/idempotency'
import { keys, NOT_MISSED_TEXT, useMissed, type Appointment } from './appointmentsApi'
import type { BookPrefill } from './BookingDialog'

// Missed (PRD #55 req. 15; tech spec decision 11): the appointments that were not kept, with Rebook
// and Close. A missed appointment is never cancelled: Close keeps it Missed, records why and takes
// it off the list.

export function MissedTab({
  canManage,
  onRebook,
  onDone,
}: {
  canManage: boolean
  onRebook: (prefill: BookPrefill) => void
  onDone: (text: string) => void
}) {
  const [from, setFrom] = useState<string | null>(null)
  const [to, setTo] = useState<string | null>(null)
  const [closing, setClosing] = useState<Appointment | null>(null)
  const missed = useMissed(from, to)
  // The row is read by id from the list as last loaded, so after a reload (a stale refusal, the job)
  // the dialog shows and sends the fresh version, with a new request id (Verify R13b). A row that
  // has left the list keeps the copy it was opened with, so the dialog can still say why.
  const closingRow = closing ? (missed.data?.items.find((a) => a.id === closing.id) ?? closing) : null
  const range = (
    <CardBody className="flex flex-wrap items-end gap-3">
      <TextField label="From" type="date" value={from ?? missed.data?.from ?? ''} onChange={(e) => e.target.value && setFrom(e.target.value)} />
      <TextField label="To" type="date" value={to ?? missed.data?.to ?? ''} onChange={(e) => e.target.value && setTo(e.target.value)} />
      <Hint>Up to 31 days.</Hint>
    </CardBody>
  )
  return (
    <Card>
      {range}
      {missed.isPending ? (
        <LoadingState label="Loading missed appointments…" />
      ) : missed.isError ? (
        <ErrorState message={missed.error.message} onRetry={() => void missed.refetch()} />
      ) : missed.data.items.length === 0 ? (
        <EmptyState title="No missed appointments" icon="check">
          Nothing was missed in this period, or each one has been rebooked or closed.
        </EmptyState>
      ) : (
        <DataTable
          label="Missed appointments"
          rows={missed.data.items}
          rowKey={(a) => a.id}
          columns={[
            { key: 'patient', header: 'Patient', cell: (a: Appointment) => <NameCell name={a.patient_name ?? 'Patient'} sub={a.patient_number} /> },
            { key: 'doctor', header: 'Doctor', cell: (a: Appointment) => a.doctor },
            { key: 'when', header: 'Date and time', cell: (a: Appointment) => `${formatDate(a.local_date)} · ${a.start}` },
            {
              key: 'status',
              header: 'Status',
              cell: (a: Appointment) => (
                <span className="flex flex-wrap items-center gap-2">
                  <Badge tone="rose">Missed</Badge>
                  <FollowUpMark followUpId={a.follow_up_id} />
                </span>
              ),
            },
            {
              key: 'actions',
              header: 'Actions',
              hideHeader: true,
              align: 'right' as const,
              cell: (a: Appointment) =>
                canManage && a.patient_id !== null ? (
                  <RowActions>
                    <Button
                      size="sm"
                      variant="primary"
                      aria-label={`Rebook ${a.patient_name}`}
                      onClick={() =>
                        onRebook({
                          branchId: a.branch_id,
                          doctorId: a.doctor_id,
                          typeId: a.appointment_type_id,
                          journeyId: a.journey_id ?? undefined,
                          rebook: {
                            appointmentId: a.id,
                            patient: { id: a.patient_id!, patient_number: a.patient_number ?? '', full_name: a.patient_name ?? '', mobile: null },
                          },
                        })
                      }
                    >
                      Rebook
                    </Button>
                    <Button size="sm" aria-label={`Close ${a.patient_name}`} onClick={() => setClosing(a)}>
                      Close
                    </Button>
                  </RowActions>
                ) : null,
            },
          ]}
        />
      )}
      {closingRow ? <CloseMissedDialog appointment={closingRow} onClose={() => setClosing(null)} onDone={(text) => { setClosing(null); onDone(text) }} /> : null}
    </Card>
  )
}

function CloseMissedDialog({ appointment, onClose, onDone }: { appointment: Appointment; onClose: () => void; onDone: (text: string) => void }) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const close = useMutation({
    mutationFn: () => {
      // The row's version: a copy changed meanwhile is refused as stale (Verify R13).
      const body = { reason: reason.trim(), version: appointment.version }
      return api<{ appointment: Appointment }>(`/appointments/${appointment.id}/close-missed`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`${appointment.patient_name}'s missed appointment was closed.`)
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'appointment_not_missed') {
        // Rebooked or closed meanwhile: say so and load the list again (Verify R11).
        void queryClient.invalidateQueries({ queryKey: keys.all })
        return setError(NOT_MISSED_TEXT)
      }
      if (err instanceof ApiError && err.field === 'reason') return setReasonError(err.message)
      if (err instanceof ApiError && err.code === 'stale_record') void queryClient.invalidateQueries({ queryKey: keys.all })
      setError(err instanceof ApiError ? err.message : String(err))
    },
  })
  const submit = () => {
    setError(null)
    if (!reason.trim()) return setReasonError('Enter the reason for closing.')
    setReasonError(undefined)
    close.mutate()
  }
  return (
    <Dialog
      title={`Close · ${appointment.patient_name}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={close.isPending} onClick={submit}>
            Close without rebooking
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        <Hint>
          The appointment on {formatDate(appointment.local_date)} at {appointment.start} stays Missed and leaves this list. To book the patient again, use Rebook.
        </Hint>
        <TextField
          label="Reason"
          required
          maxLength={200}
          error={reasonError}
          value={reason}
          onChange={(e) => {
            setReason(e.target.value)
            setReasonError(undefined)
          }}
        />
      </form>
    </Dialog>
  )
}
