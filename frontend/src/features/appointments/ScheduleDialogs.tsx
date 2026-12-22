import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { DataTable, NameCell } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { useRequestId } from '../reception/idempotency'
import { keys, type Appointment, type DoctorRef, type Holiday, type Leave } from './appointmentsApi'

// The forms of Holidays and leave and the clash dialog (PRD #55 req. 2 to 4). A save over days that
// already hold Scheduled appointments succeeds; the clash dialog lists them and nothing is moved.

export type Saved<T> = { clashes: Appointment[] } & T

export function ClashDialog({ clashes, onClose }: { clashes: Appointment[]; onClose: () => void }) {
  return (
    <Dialog
      title="Appointments affected"
      wide
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Done</Button>
          <Link to="/reception/appointments?tab=attention" onClick={onClose}>
            Open Needs attention
          </Link>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Note tone="warn">
          Nothing was moved or cancelled. {clashes.length === 1 ? 'This appointment' : `These ${clashes.length} appointments`} now fall on the blocked time. Reschedule or cancel each one in Needs attention.
        </Note>
        <DataTable
          label="Clashing appointments"
          rows={clashes}
          rowKey={(a) => a.id}
          columns={[
            { key: 'patient', header: 'Patient', cell: (a: Appointment) => <NameCell name={a.patient_name ?? 'Patient'} sub={a.patient_number} /> },
            { key: 'doctor', header: 'Doctor', cell: (a: Appointment) => a.doctor },
            { key: 'date', header: 'Date', cell: (a: Appointment) => formatDate(a.local_date) },
            { key: 'time', header: 'Time', cell: (a: Appointment) => a.start },
          ]}
        />
      </div>
    </Dialog>
  )
}

type Failure = (err: unknown) => void
const failureOf =
  (fields: Record<string, (message: string) => void>, general: (message: string) => void): Failure =>
  (err) => {
    if (!(err instanceof ApiError)) return general(String(err))
    const set = err.field ? fields[err.field] : undefined
    if (set) set(err.message)
    else general(err.message)
  }

export function HolidayDialog({
  holiday,
  onClose,
  onSaved,
}: {
  holiday: Holiday | null
  onClose: () => void
  onSaved: (out: Saved<{ holiday: Holiday }>) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [date, setDate] = useState(holiday?.holiday_date ?? '')
  const [name, setName] = useState(holiday?.name ?? '')
  const [errors, setErrors] = useState<{ date?: string; name?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => {
      const body = { holiday_date: date, name: name.trim() }
      return holiday
        ? api<Saved<{ holiday: Holiday }>>(`/appointments/holidays/${holiday.id}`, { method: 'PATCH', json: { ...body, version: holiday.version } })
        : api<Saved<{ holiday: Holiday }>>('/appointments/holidays', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (out) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onSaved(out)
    },
    onError: failureOf({ holiday_date: (m) => setErrors({ date: m }), name: (m) => setErrors({ name: m }) }, setError),
  })
  const submit = () => {
    setError(null)
    const found = { ...(date ? {} : { date: 'Enter the date.' }), ...(name.trim() ? {} : { name: 'Enter the name.' }) }
    setErrors(found)
    if (Object.keys(found).length === 0) save.mutate()
  }
  return (
    <SidePanel
      title={holiday ? 'Edit holiday' : 'Add holiday'}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save holiday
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
        <Hint>A clinic holiday blocks new bookings for every doctor at this branch on that date. Appointments already booked are listed, not moved.</Hint>
        <TextField label="Date" type="date" value={date} error={errors.date} onChange={(e) => { setDate(e.target.value); setErrors({}) }} />
        <TextField label="Name" maxLength={150} value={name} error={errors.name} onChange={(e) => { setName(e.target.value); setErrors({}) }} />
      </form>
    </SidePanel>
  )
}

type LeaveErrors = { doctor?: string; from?: string; to?: string; fromTime?: string; toTime?: string; reason?: string }

export function LeaveDialog({
  leave,
  doctors,
  onClose,
  onSaved,
}: {
  leave: Leave | null
  doctors: DoctorRef[]
  onClose: () => void
  onSaved: (out: Saved<{ leave: Leave }>) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [doctorId, setDoctorId] = useState(leave ? String(leave.doctor_id) : '')
  const [from, setFrom] = useState(leave?.date_from ?? '')
  const [to, setTo] = useState(leave && leave.date_to !== leave.date_from ? leave.date_to : '')
  const [part, setPart] = useState(Boolean(leave?.from_time))
  const [fromTime, setFromTime] = useState(leave?.from_time ?? '')
  const [toTime, setToTime] = useState(leave?.to_time ?? '')
  const [reason, setReason] = useState(leave?.reason ?? '')
  const [errors, setErrors] = useState<LeaveErrors>({})
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => {
      const body = {
        doctor_id: Number(doctorId),
        date_from: from,
        date_to: part ? from : to || from,
        ...(part ? { from_time: fromTime, to_time: toTime } : {}),
        ...(reason.trim() ? { reason: reason.trim() } : {}),
      }
      return leave
        ? api<Saved<{ leave: Leave }>>(`/appointments/leave/${leave.id}`, { method: 'PATCH', json: { ...body, version: leave.version } })
        : api<Saved<{ leave: Leave }>>('/appointments/leave', { json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (out) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      onSaved(out)
    },
    onError: failureOf(
      {
        doctor_id: (m) => setErrors({ doctor: m }),
        date_from: (m) => setErrors({ from: m }),
        date_to: (m) => setErrors({ to: m }),
        from_time: (m) => setErrors({ fromTime: m }),
        to_time: (m) => setErrors({ toTime: m }),
        reason: (m) => setErrors({ reason: m }),
      },
      setError,
    ),
  })
  const submit = () => {
    setError(null)
    const found: LeaveErrors = {
      ...(doctorId ? {} : { doctor: 'Choose the doctor.' }),
      ...(from ? {} : { from: 'Enter the first day.' }),
      ...(part && !fromTime ? { fromTime: 'Enter the start time.' } : {}),
      ...(part && !toTime ? { toTime: 'Enter the end time.' } : {}),
    }
    setErrors(found)
    if (Object.keys(found).length === 0) save.mutate()
  }
  const touch = <T,>(set: (v: T) => void) => (v: T) => {
    set(v)
    setErrors({})
  }
  return (
    <SidePanel
      title={leave ? 'Edit leave' : 'Add leave'}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={save.isPending} onClick={submit}>
            Save leave
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? (
          <div className="md:col-span-2">
            <Note tone="error">{error}</Note>
          </div>
        ) : null}
        <Select
          label="Doctor"
          className="md:col-span-2"
          value={doctorId}
          error={errors.doctor}
          onChange={(e) => touch(setDoctorId)(e.target.value)}
          options={[{ value: '', label: 'Choose…' }, ...doctors.map((d) => ({ value: d.id, label: d.name }))]}
        />
        <TextField label="From date" type="date" value={from} error={errors.from} onChange={(e) => touch(setFrom)(e.target.value)} />
        {part ? null : <TextField label="To date" type="date" hint="Leave empty for one day." value={to} error={errors.to} onChange={(e) => touch(setTo)(e.target.value)} />}
        <div className="md:col-span-2">
          <Checkbox label="Part of a day only" checked={part} onChange={(e) => touch(setPart)(e.target.checked)} />
        </div>
        {part ? (
          <>
            <TextField label="From time" type="time" value={fromTime} error={errors.fromTime} onChange={(e) => touch(setFromTime)(e.target.value)} />
            <TextField label="To time" type="time" value={toTime} error={errors.toTime} onChange={(e) => touch(setToTime)(e.target.value)} />
          </>
        ) : null}
        <TextField label="Reason" className="md:col-span-2" maxLength={200} value={reason} error={errors.reason} onChange={(e) => touch(setReason)(e.target.value)} />
      </form>
    </SidePanel>
  )
}
