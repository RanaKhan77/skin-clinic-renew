import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { DataTable } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { Hint, Note } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { formatDate, formatDateTime } from '../../lib/format'
import { BookingDialog, type BookPrefill } from '../appointments/BookingDialog'
import { OpSlipDialog } from '../reception/OpSlip'
import type { Slip } from '../reception/receptionApi'
import { LogCallPanel } from './LogCallPanel'
import { useRequestId } from '../reception/idempotency'
import {
  keys, NOT_OPEN_TEXT, useCalls, who, whatText,
  type Call, type CallTarget, type FollowUp,
} from './followupsApi'

// The dialogs of a follow-up row, shared by Reception › Follow-ups and the journey page: Log call, the call
// history, Close and Reopen with a reason, and the booking dialog (F-08's, in its follow-up form).

export type Action =
  | { kind: 'call' | 'calls'; target: CallTarget }
  | { kind: 'close' | 'reopen'; row: FollowUp }
  | { kind: 'book'; prefill: BookPrefill }

export function FollowUpDialogs({
  action,
  rows,
  onClose,
  onDone,
}: {
  action: Action | null
  /** The rows as last loaded: a dialog opened on a row reads its fresh copy, so a retry after a stale refusal sends the new version. */
  rows?: FollowUp[]
  onClose: () => void
  onDone: (text: string) => void
}) {
  const [slip, setSlip] = useState<Slip | null>(null)
  const fresh = (row: FollowUp) => rows?.find((r) => r.id === row.id) ?? row
  if (slip)
    return (
      <OpSlipDialog
        slip={slip}
        onClose={() => {
          setSlip(null)
          onClose()
        }}
      />
    )
  if (!action) return null
  switch (action.kind) {
    case 'call':
      return <LogCallPanel target={action.target} onClose={onClose} onDone={onDone} />
    case 'calls':
      return <CallsDialog target={action.target} onClose={onClose} />
    case 'close':
    case 'reopen':
      return <ReasonDialog mode={action.kind} row={fresh(action.row)} onClose={onClose} onDone={onDone} />
    case 'book': {
      const f = action.prefill.followUp
      const current = f ? rows?.find((r) => r.id === f.id) : undefined
      const prefill = f && current ? { ...action.prefill, followUp: { ...f, version: current.version } } : action.prefill
      return <BookingDialog prefill={prefill} onClose={onClose} onBooked={onDone} onSlip={setSlip} />
    }
  }
}

// --- Call history ----------------------------------------------------------------------------------------------

function CallsDialog({ target, onClose }: { target: CallTarget; onClose: () => void }) {
  const calls = useCalls(target)
  return (
    <Dialog title={`Calls · ${who(target.patient)}`} wide onClose={onClose} footer={<Button onClick={onClose}>Close</Button>}>
      {calls.isPending ? (
        <LoadingState label="Loading the calls…" />
      ) : calls.isError ? (
        <ErrorState title="The calls could not be loaded" message={calls.error.message} onRetry={() => void calls.refetch()} />
      ) : calls.data.items.length === 0 ? (
        <EmptyState title="No call has been logged yet" icon="clock">
          Use Log call to keep the outcome of each call.
        </EmptyState>
      ) : (
        <DataTable
          label="Calls"
          rows={calls.data.items}
          rowKey={(c) => c.id}
          columns={[
            { key: 'when', header: 'When', cell: (c: Call) => formatDateTime(c.called_at) },
            { key: 'outcome', header: 'Outcome', cell: (c: Call) => c.outcome },
            { key: 'next', header: 'Next call', cell: (c: Call) => (c.next_call_on ? formatDate(c.next_call_on) : '—') },
            { key: 'note', header: 'Note', cell: (c: Call) => c.note },
            { key: 'by', header: 'By', cell: (c: Call) => c.by },
          ]}
        />
      )}
    </Dialog>
  )
}

// --- Close and Reopen ------------------------------------------------------------------------------------------

function ReasonDialog({ mode, row, onClose, onDone }: { mode: 'close' | 'reopen'; row: FollowUp; onClose: () => void; onDone: (text: string) => void }) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const closing = mode === 'close'
  const name = who(row.patient_name)
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const send = useMutation({
    mutationFn: () => {
      // The row's version: a copy changed meanwhile is refused as stale.
      const body = { version: row.version, reason: reason.trim() }
      return api<{ follow_up: FollowUp }>(`/followups/${row.id}/${mode}`, { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: () => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onDone(`The follow-up of ${name} was ${closing ? 'closed' : 'reopened'}.`)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      if (err.field === 'reason') return setReasonError(err.message)
      void queryClient.invalidateQueries({ queryKey: keys.all })
      setError(err.code === 'follow_up_not_open' ? NOT_OPEN_TEXT : err.message)
    },
  })
  const submit = () => {
    setError(null)
    if (!reason.trim()) return setReasonError(`Enter the reason for ${closing ? 'closing' : 'reopening'}.`)
    setReasonError(undefined)
    send.mutate()
  }
  const label = closing ? 'Close follow-up' : 'Reopen follow-up'
  return (
    <Dialog
      title={`${label} · ${name}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={send.isPending} onClick={submit}>
            {label}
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
          {whatText(row)}, due {formatDate(row.due_on)}.{' '}
          {closing ? 'It leaves the lists. It can be reopened from the treatment journey.' : 'It goes back on the lists.'}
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
