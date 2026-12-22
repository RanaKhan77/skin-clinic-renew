import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { ChoiceGroup } from '../../components/ui/ChoiceGroup'
import { DataTable } from '../../components/ui/DataTable'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { keys, type AdminUser } from '../admin/adminApi'
import { MasterFields } from './MasterForm'
import {
  formTitle,
  masterKeys,
  WEEKDAYS,
  type DoctorBranches,
  type DoctorSchedule,
  type DoctorUser,
  type MasterMeta,
  type MasterRecord,
  type MasterRow,
  type Timing,
} from './mastersApi'

// The doctor form (F-04-T5; PRD #25 req. 2; A.1 9.13.5): the profile from the catalogue's fields,
// then — once the doctor exists — where the doctor consults, the weekly timings of each branch and
// the linked user account. Each part saves on its own and moves the doctor's version, which the
// form carries to the next save (inv#11). Slots, holidays, leave and booking are F-08.

const FILES = { photo_file_id: 'doctor_photo', signature_file_id: 'doctor_signature' }

export function DoctorForm({ meta, record, onClose }: { meta: MasterMeta; record: MasterRecord | null; onClose: () => void }) {
  const formId = useId()
  const [busy, setBusy] = useState(false)
  const [doctor, setDoctor] = useState<MasterRecord | null>(record)
  const [version, setVersion] = useState(record?.version ?? 0)
  const [created, setCreated] = useState(false)
  // Typing in the doctor's own fields is unsaved until Save; a save of branches, timings or the linked user moves the
  // version but must not clear it. The panel's saved mark follows the version only while those fields are clean.
  const [mainDirty, setMainDirty] = useState(false)
  const [mark, setMark] = useState(version)
  if (version !== mark && !mainDirty) setMark(version)
  const title = formTitle(meta, doctor ? String(doctor.values.name ?? '') : null)

  const saved = (row: MasterRow, isNew: boolean) => {
    if (!isNew) return onClose()
    setDoctor({ ...row, refs: {} })
    setVersion(row.version)
    setCreated(true)
    setMainDirty(false)
  }

  return (
    <SidePanel
      full
      savedMark={mark}
      title={title}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>{created || !meta.may_manage ? 'Close' : 'Cancel'}</PanelCancel>
          {meta.may_manage ? (
            <Button type="submit" form={formId} variant="primary" busy={busy}>
              {doctor ? 'Save' : 'Save and continue'}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-6">
        {created ? <Note tone="ok">Doctor saved. Add where the doctor consults and the weekly timings below.</Note> : null}
        <div onInput={() => setMainDirty(true)}>
        <MasterFields
          key={doctor?.id ?? 'new'}
          meta={meta}
          record={doctor}
          version={version}
          formId={formId}
          onSaved={saved}
          onBusy={setBusy}
          fileCategories={FILES}
          className="grid gap-4 md:grid-cols-2 xl:grid-cols-3"
        />
        </div>
        {doctor ? (
          <>
            <Branches doctorId={doctor.id} version={version} onVersion={setVersion} canManage={meta.may_manage} />
            <Timings doctorId={doctor.id} version={version} onVersion={setVersion} canManage={meta.may_manage} />
            <LinkedUser doctorId={doctor.id} version={version} onVersion={setVersion} canManage={meta.may_manage} />
          </>
        ) : (
          <Hint>Where the doctor consults, the weekly timings and the linked user are added once the doctor is saved.</Hint>
        )}
      </div>
    </SidePanel>
  )
}

type Part = { doctorId: number; version: number; onVersion: (version: number) => void; canManage: boolean }

const errorText = (err: unknown) => (err instanceof ApiError ? err.message : String(err))

/** The branches where the doctor consults, within the user's own branches (the server keeps the
 *  links to branches the user cannot see). */
function Branches({ doctorId, version, onVersion, canManage }: Part) {
  const { user } = useAuth()
  const client = useQueryClient()
  const query = useQuery({ queryKey: masterKeys.doctorBranches(doctorId), queryFn: () => api<DoctorBranches>(`/admin/masters/doctors/${doctorId}/branches`) })
  const [chosen, setChosen] = useState<number[] | null>(null)
  const [done, setDone] = useState(false)
  const ids = chosen ?? query.data?.branch_ids ?? []
  const save = useMutation({
    mutationFn: () => api<DoctorBranches>(`/admin/masters/doctors/${doctorId}/branches`, { method: 'PUT', json: { branch_ids: ids, version } }),
    onSuccess: (out) => {
      onVersion(out.version)
      setChosen(out.branch_ids)
      setDone(true)
      client.setQueryData(masterKeys.doctorBranches(doctorId), out)
    },
  })
  return (
    <section className="flex flex-col gap-3" aria-label="Where the doctor consults">
      <h3>Branches</h3>
      {query.isPending ? (
        <LoadingState label="Loading branches…" />
      ) : query.isError ? (
        <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
      ) : (
        <>
          {save.isError ? <Note tone="error">{errorText(save.error)}</Note> : null}
          {done ? <Note tone="ok">Branches saved.</Note> : null}
          <ChoiceGroup legend="Consults at">
            {(user?.branches ?? []).map((b) => (
              <Checkbox
                key={b.id}
                variant="chip"
                label={`${b.code} · ${b.name}`}
                checked={ids.includes(b.id)}
                disabled={!canManage}
                onChange={(e) => {
                  setDone(false)
                  setChosen(e.target.checked ? [...ids, b.id] : ids.filter((i) => i !== b.id))
                }}
              />
            ))}
          </ChoiceGroup>
          {canManage ? (
            <div>
              <Button size="sm" busy={save.isPending} onClick={() => save.mutate()}>
                Save branches
              </Button>
            </div>
          ) : null}
        </>
      )}
    </section>
  )
}

type TimingDraft = Record<keyof Omit<Timing, 'id'>, string>
const hm = (t: string | null) => (t ? t.slice(0, 5) : '')
const toDraft = (t: Timing): TimingDraft => ({
  weekday: String(t.weekday),
  start_time: hm(t.start_time),
  end_time: hm(t.end_time),
  slot_minutes: t.slot_minutes === null ? '' : String(t.slot_minutes),
  break_start: hm(t.break_start),
  break_end: hm(t.break_end),
  valid_from: t.valid_from ?? '',
  valid_to: t.valid_to ?? '',
})
const blank: TimingDraft = { weekday: '0', start_time: '', end_time: '', slot_minutes: '', break_start: '', break_end: '', valid_from: '', valid_to: '' }
const orNull = (s: string) => (s.trim() === '' ? null : s.trim())

/** The weekly timings of one branch: day, start, end, slot length, break and validity. */
function Timings({ doctorId, version, onVersion, canManage }: Part) {
  const { user } = useAuth()
  const branches = user?.branches ?? []
  const [branchId, setBranchId] = useState<number | null>(user?.active_branch_id ?? branches[0]?.id ?? null)
  if (branchId === null) return null
  return (
    <section className="flex flex-col gap-3" aria-label="Weekly timings">
      <h3>Weekly timings</h3>
      <Select
        label="Timings for branch"
        className="max-w-[360px]"
        value={branchId}
        onChange={(e) => setBranchId(Number(e.target.value))}
        options={branches.map((b) => ({ value: b.id, label: `${b.code} · ${b.name}` }))}
      />
      <BranchTimings key={branchId} doctorId={doctorId} branchId={branchId} version={version} onVersion={onVersion} canManage={canManage} />
    </section>
  )
}

function BranchTimings({ doctorId, branchId, version, onVersion, canManage }: Part & { branchId: number }) {
  const client = useQueryClient()
  const path = `/admin/masters/doctors/${doctorId}/schedule?branch_id=${branchId}`
  const query = useQuery({ queryKey: masterKeys.schedule(doctorId, branchId), queryFn: () => api<DoctorSchedule>(path) })
  const [rows, setRows] = useState<TimingDraft[] | null>(null)
  const [done, setDone] = useState(false)
  const list = rows ?? (query.data?.rows ?? []).map(toDraft)
  const change = (i: number, name: keyof TimingDraft, value: string) => {
    setDone(false)
    setRows(list.map((r, j) => (j === i ? { ...r, [name]: value } : r)))
  }
  const save = useMutation({
    mutationFn: () =>
      api<DoctorSchedule>(path, {
        method: 'PUT',
        json: {
          version,
          rows: list.map((r) => ({
            weekday: Number(r.weekday),
            start_time: r.start_time,
            end_time: r.end_time,
            slot_minutes: orNull(r.slot_minutes) === null ? null : Number(r.slot_minutes),
            break_start: orNull(r.break_start),
            break_end: orNull(r.break_end),
            valid_from: orNull(r.valid_from),
            valid_to: orNull(r.valid_to),
          })),
        },
      }),
    onSuccess: (out) => {
      onVersion(out.version)
      setRows(out.rows.map(toDraft))
      setDone(true)
      client.setQueryData(masterKeys.schedule(doctorId, branchId), out)
    },
  })
  if (query.isPending) return <LoadingState label="Loading timings…" />
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
  const n = (i: number) => `row ${i + 1}`
  const time = (i: number, name: keyof TimingDraft, label: string) => (
    <TextField label={`${label}, ${n(i)}`} hideLabel type="time" className="min-w-[130px]" disabled={!canManage} value={list[i]![name]} onChange={(e) => change(i, name, e.target.value)} />
  )
  const date = (i: number, name: keyof TimingDraft, label: string) => (
    <TextField label={`${label}, ${n(i)}`} hideLabel type="date" className="min-w-[150px]" disabled={!canManage} value={list[i]![name]} onChange={(e) => change(i, name, e.target.value)} />
  )
  const indexed = list.map((r, i) => ({ ...r, i }))
  return (
    <>
      {save.isError ? <Note tone="error">{errorText(save.error)}</Note> : null}
      {done ? <Note tone="ok">Timings saved.</Note> : null}
      <DataTable
        label="Weekly timings"
        rows={indexed}
        rowKey={(r) => r.i}
        empty={<Hint className="p-3">No timings at this branch yet.</Hint>}
        columns={[
          {
            key: 'day',
            header: 'Day',
            cell: (r) => (
              <Select
                label={`Day, ${n(r.i)}`}
                hideLabel
                className="min-w-[140px]"
                disabled={!canManage}
                value={r.weekday}
                onChange={(e) => change(r.i, 'weekday', e.target.value)}
                options={WEEKDAYS.map((d, k) => ({ value: k, label: d }))}
              />
            ),
          },
          { key: 'start', header: 'Start', cell: (r) => time(r.i, 'start_time', 'Start') },
          { key: 'end', header: 'End', cell: (r) => time(r.i, 'end_time', 'End') },
          {
            key: 'slot',
            header: 'Slot (min)',
            cell: (r) => (
              <TextField
                label={`Slot minutes, ${n(r.i)}`}
                hideLabel
                className="min-w-[80px]"
                inputMode="numeric"
                placeholder="Setting"
                disabled={!canManage}
                value={r.slot_minutes}
                onChange={(e) => change(r.i, 'slot_minutes', e.target.value)}
              />
            ),
          },
          // Each pair sits in one column, from above to, so every column fits the dialog (Verify R8).
          {
            key: 'break',
            header: 'Break (from, to)',
            cell: (r) => (
              <div className="flex flex-col gap-2">
                {time(r.i, 'break_start', 'Break from')}
                {time(r.i, 'break_end', 'Break to')}
              </div>
            ),
          },
          {
            key: 'valid',
            header: 'Valid (from, to)',
            cell: (r) => (
              <div className="flex flex-col gap-2">
                {date(r.i, 'valid_from', 'Valid from')}
                {date(r.i, 'valid_to', 'Valid to')}
              </div>
            ),
          },
          ...(canManage
            ? [
                {
                  key: 'remove',
                  header: 'Remove',
                  hideHeader: true,
                  cell: (r: { i: number }) => (
                    <Button size="sm" variant="ghost" aria-label={`Remove ${n(r.i)}`} onClick={() => setRows(list.filter((_, j) => j !== r.i))}>
                      Remove
                    </Button>
                  ),
                },
              ]
            : []),
        ]}
      />
      {canManage ? (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon="plus" onClick={() => setRows([...list, { ...blank }])}>
            Add a timing
          </Button>
          <Button size="sm" busy={save.isPending} onClick={() => save.mutate()}>
            Save timings
          </Button>
        </div>
      ) : null}
      <Hint>An empty slot uses the clinic setting. Timings on the same day may not overlap.</Hint>
    </>
  )
}

/** The doctor's user account (one user per doctor), chosen from the users the user may see. */
function LinkedUser({ doctorId, version, onVersion, canManage }: Part) {
  const { can } = useAuth()
  const client = useQueryClient()
  const canList = can('admin.users.view')
  const query = useQuery({ queryKey: masterKeys.doctorUser(doctorId), queryFn: () => api<DoctorUser>(`/admin/masters/doctors/${doctorId}/user`) })
  const users = useQuery({ queryKey: keys.users, queryFn: () => api<AdminUser[]>('/admin/users'), enabled: canList })
  const [chosen, setChosen] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const value = chosen ?? (query.data?.user ? String(query.data.user.id) : '')
  const save = useMutation({
    mutationFn: () =>
      api<DoctorUser>(`/admin/masters/doctors/${doctorId}/user`, { method: 'PUT', json: { user_id: value ? Number(value) : null, version } }),
    onSuccess: (out) => {
      onVersion(out.version)
      setDone(true)
      client.setQueryData(masterKeys.doctorUser(doctorId), out)
    },
  })
  if (query.isPending) return <LoadingState label="Loading the linked user…" />
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
  const current = query.data.user
  const options = [
    { value: '', label: 'No linked user' },
    ...(current && !(users.data ?? []).some((u) => u.id === current.id) ? [{ value: current.id, label: `${current.full_name} (${current.username})` }] : []),
    ...(users.data ?? []).filter((u) => u.is_active || u.id === current?.id).map((u) => ({ value: u.id, label: `${u.full_name} (${u.username})` })),
  ]
  const locked = query.data.has_hidden_user
  return (
    <section className="flex flex-col gap-3" aria-label="Linked user">
      <h3>User account</h3>
      {save.isError ? <Note tone="error">{errorText(save.error)}</Note> : null}
      {done ? <Note tone="ok">User link saved.</Note> : null}
      {locked ? <Note tone="info">This doctor is linked to a user outside your branches: an administrator of every branch can change the link.</Note> : null}
      <div className="flex flex-wrap items-end gap-2">
        <Select
          label="Linked user"
          className="min-w-[260px]"
          disabled={!canManage || locked || !canList}
          hint={canList ? 'The doctor’s sign-in; one user per doctor.' : 'Users are listed for users who may view Users & roles.'}
          value={value}
          onChange={(e) => {
            setDone(false)
            setChosen(e.target.value)
          }}
          options={options}
        />
        {canManage && canList && !locked ? (
          <Button size="sm" busy={save.isPending} onClick={() => save.mutate()}>
            Save user link
          </Button>
        ) : null}
      </div>
    </section>
  )
}
