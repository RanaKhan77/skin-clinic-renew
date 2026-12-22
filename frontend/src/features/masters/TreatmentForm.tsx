import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { ChoiceGroup } from '../../components/ui/ChoiceGroup'
import { DataTable, RowActions } from '../../components/ui/DataTable'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError, newRequestId } from '../../lib/api'
import { MasterFields, type RenderField } from './MasterForm'
import { formTitle, masterKeys, money, type MasterMeta, type MasterRecord, type MasterRow, type Rate, type Rates, type Requirement } from './mastersApi'

// The procedure (treatment) form (F-04-T5; PRD #25 req. 3; A.1 9.13.6): the fields from the
// catalogue, then — once the procedure exists — its rate history with "Add a rate from date" (a
// new rate applies to new bills only; saved bills keep theirs, inv#10) and its required details.

const DETAIL_TYPES = [
  { value: 'text', label: 'Text' },
  { value: 'number', label: 'Number' },
  { value: 'choice', label: 'Choice' },
  { value: 'photo', label: 'Photo' },
]

/** "Pay before the queue": the clinic setting (empty), always, or never (bill after). */
const renderField: RenderField = (field, value, set, error) => {
  if (field.name !== 'payment_before_queue') return undefined
  return (
    <Select
      label="Pay before the queue"
      error={error}
      value={value === true ? 'true' : value === false ? 'false' : ''}
      onChange={(e) => set(e.target.value === '' ? null : e.target.value === 'true')}
      options={[
        { value: '', label: 'As the clinic setting' },
        { value: 'true', label: 'Always' },
        { value: 'false', label: 'Never (bill after)' },
      ]}
    />
  )
}

export function TreatmentForm({ meta, record, onClose }: { meta: MasterMeta; record: MasterRecord | null; onClose: () => void }) {
  const formId = useId()
  const [busy, setBusy] = useState(false)
  const [treatment, setTreatment] = useState<MasterRecord | null>(record)
  const [version, setVersion] = useState(record?.version ?? 0)
  const [created, setCreated] = useState(false)

  const saved = (row: MasterRow, isNew: boolean) => {
    if (!isNew) return onClose()
    setTreatment({ ...row, refs: {} })
    setVersion(row.version)
    setCreated(true)
  }

  return (
    <SidePanel
      wide
      title={formTitle(meta, treatment ? String(treatment.values.name ?? '') : null)}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>{created || !meta.may_manage ? 'Close' : 'Cancel'}</PanelCancel>
          {meta.may_manage ? (
            <Button type="submit" form={formId} variant="primary" busy={busy}>
              {treatment ? 'Save' : 'Save and continue'}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-6">
        {created ? <Note tone="ok">Procedure saved. Add its rate and required details below.</Note> : null}
        <MasterFields
          key={treatment?.id ?? 'new'}
          meta={meta}
          record={treatment}
          version={version}
          formId={formId}
          onSaved={saved}
          onBusy={setBusy}
          renderField={renderField}
          className="grid gap-4 md:grid-cols-2 xl:grid-cols-3"
        />
        {treatment ? (
          <>
            <RateHistory treatmentId={treatment.id} canManage={meta.may_manage} />
            <RequiredDetails treatmentId={treatment.id} version={version} onVersion={setVersion} canManage={meta.may_manage} />
          </>
        ) : (
          <Hint>The rate and the required details are added once the procedure is saved.</Hint>
        )}
      </div>
    </SidePanel>
  )
}

const errorText = (err: unknown) => (err instanceof ApiError ? err.message : String(err))

function rateStatus(rate: Rate, current: Rate | null) {
  if (!rate.is_active) return <Badge tone="grey">Withdrawn</Badge>
  if (current?.id === rate.id) return <Badge tone="teal">In force</Badge>
  if (rate.may_withdraw) return <Badge tone="blue">Planned</Badge>
  return <Badge tone="grey">Earlier</Badge>
}

/** Every dated rate, newest first, and a new rate from a date (today or later). */
function RateHistory({ treatmentId, canManage }: { treatmentId: number; canManage: boolean }) {
  const client = useQueryClient()
  const query = useQuery({ queryKey: masterKeys.rates(treatmentId), queryFn: () => api<Rates>(`/admin/masters/treatments/${treatmentId}/rates`) })
  const [amount, setAmount] = useState('')
  const [from, setFrom] = useState('')
  const [requestId, setRequestId] = useState(newRequestId)
  const [errors, setErrors] = useState<{ amount?: string; effective_from?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const refresh = () => client.invalidateQueries({ queryKey: masterKeys.rates(treatmentId) })

  const add = useMutation({
    mutationFn: () =>
      api<Rate>(`/admin/masters/treatments/${treatmentId}/rates`, { json: { amount: amount.trim(), effective_from: from }, idempotencyKey: requestId }),
    onSuccess: async () => {
      setAmount('')
      setFrom('')
      setRequestId(newRequestId())
      await refresh()
    },
    onError: (err) => {
      if (err instanceof ApiError && (err.field === 'amount' || err.field === 'effective_from')) setErrors({ [err.field]: err.message })
      else setError(errorText(err))
    },
  })
  const withdraw = useMutation({
    mutationFn: (rate: Rate) => api<Rate>(`/admin/masters/treatments/${treatmentId}/rates/${rate.id}/deactivate`, { json: { version: rate.version } }),
    onSuccess: () => refresh(),
    onError: (err) => setError(errorText(err)),
  })

  const submit = () => {
    setError(null)
    const found: typeof errors = {}
    if (!amount.trim()) found.amount = 'Enter the rate'
    if (!from) found.effective_from = 'Choose the date it starts'
    setErrors(found)
    if (!found.amount && !found.effective_from) add.mutate()
  }

  return (
    <section className="flex flex-col gap-3" aria-label="Rates">
      <h3>Rate history</h3>
      {error ? <Note tone="error">{error}</Note> : null}
      {query.isPending ? (
        <LoadingState label="Loading rates…" />
      ) : query.isError ? (
        <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
      ) : (
        <DataTable<Rate>
          label="Rate history"
          rows={query.data.items}
          rowKey={(r) => r.id}
          muted={(r) => !r.is_active}
          empty={<Hint className="p-3">No rate yet: add the first one below.</Hint>}
          columns={[
            { key: 'from', header: 'From', cell: (r) => r.effective_from },
            { key: 'amount', header: 'Rate (before GST)', align: 'right', cell: (r) => money(r.amount) },
            { key: 'status', header: 'Status', cell: (r) => rateStatus(r, query.data.current) },
            {
              key: 'actions',
              header: 'Actions',
              hideHeader: true,
              align: 'right',
              cell: (r) =>
                canManage && r.may_withdraw ? (
                  <RowActions>
                    <Button
                      size="sm"
                      variant="danger"
                      aria-label={`Withdraw the rate from ${r.effective_from}`}
                      busy={withdraw.isPending && withdraw.variables?.id === r.id}
                      onClick={() => withdraw.mutate(r)}
                    >
                      Withdraw
                    </Button>
                  </RowActions>
                ) : null,
            },
          ]}
        />
      )}
      {canManage ? (
        <ChoiceGroup legend="Add a rate from date">
          <div className="flex w-full flex-wrap items-start gap-2">
            <TextField
              label="New rate (₹, before GST)"
              inputMode="decimal"
              className="min-w-[180px] flex-1"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              error={errors.amount}
            />
            <TextField
              label="From date"
              type="date"
              className="min-w-[160px] flex-1"
              value={from}
              onChange={(e) => setFrom(e.target.value)}
              error={errors.effective_from}
            />
            <div className="flex items-end self-stretch">
              <Button busy={add.isPending} onClick={submit}>
                Add rate
              </Button>
            </div>
          </div>
        </ChoiceGroup>
      ) : null}
      <Hint>A new rate applies from its date to new bills only. A rate already in force cannot be withdrawn: add a new one instead.</Hint>
    </section>
  )
}

type DetailDraft = { id?: number; label: string; detail_type: string; required: boolean; sort_order: string }

/** The details a procedure records each time (label, type, required, order), saved together. */
function RequiredDetails({ treatmentId, version, onVersion, canManage }: { treatmentId: number; version: number; onVersion: (v: number) => void; canManage: boolean }) {
  const client = useQueryClient()
  const query = useQuery({
    queryKey: masterKeys.requirements(treatmentId),
    queryFn: () => api<{ version: number; items: Requirement[] }>(`/admin/masters/treatments/${treatmentId}/requirements`),
  })
  const [rows, setRows] = useState<DetailDraft[] | null>(null)
  const [done, setDone] = useState(false)
  const list: DetailDraft[] =
    rows ?? (query.data?.items ?? []).map((r) => ({ id: r.id, label: r.label, detail_type: r.detail_type, required: r.required, sort_order: r.sort_order === null ? '' : String(r.sort_order) }))
  const change = (i: number, patch: Partial<DetailDraft>) => {
    setDone(false)
    setRows(list.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  }
  const save = useMutation({
    mutationFn: () =>
      api<{ version: number; items: Requirement[] }>(`/admin/masters/treatments/${treatmentId}/requirements`, {
        method: 'PUT',
        json: {
          version,
          items: list.map(({ id, label, detail_type, required, sort_order }) => ({
            ...(id !== undefined ? { id } : {}),
            label: label.trim(),
            detail_type,
            required,
            sort_order: sort_order.trim() === '' ? null : Number(sort_order),
          })),
        },
      }),
    onSuccess: (out) => {
      onVersion(out.version)
      setRows(null)
      setDone(true)
      client.setQueryData(masterKeys.requirements(treatmentId), out)
    },
  })
  if (query.isPending) return <LoadingState label="Loading required details…" />
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
  const n = (i: number) => `row ${i + 1}`
  const indexed = list.map((r, i) => ({ ...r, i }))
  return (
    <section className="flex flex-col gap-3" aria-label="Details recorded for this procedure">
      <h3>Required details</h3>
      {save.isError ? <Note tone="error">{errorText(save.error)}</Note> : null}
      {done ? <Note tone="ok">Required details saved.</Note> : null}
      <DataTable
        label="Required details"
        rows={indexed}
        rowKey={(r) => r.i}
        empty={<Hint className="p-3">No required details.</Hint>}
        columns={[
          {
            key: 'label',
            header: 'Label',
            cell: (r) => <TextField label={`Label, ${n(r.i)}`} hideLabel className="min-w-[200px]" disabled={!canManage} maxLength={150} value={r.label} onChange={(e) => change(r.i, { label: e.target.value })} />,
          },
          {
            key: 'type',
            header: 'Type',
            cell: (r) => (
              <Select label={`Type, ${n(r.i)}`} hideLabel className="min-w-[130px]" disabled={!canManage} value={r.detail_type} onChange={(e) => change(r.i, { detail_type: e.target.value })} options={DETAIL_TYPES} />
            ),
          },
          {
            key: 'required',
            header: 'Required',
            cell: (r) => <Checkbox label={`Required, ${n(r.i)}`} hideLabel disabled={!canManage} checked={r.required} onChange={(e) => change(r.i, { required: e.target.checked })} />,
          },
          {
            key: 'order',
            header: 'Order',
            cell: (r) => (
              <TextField label={`Order, ${n(r.i)}`} hideLabel inputMode="numeric" disabled={!canManage} value={r.sort_order} onChange={(e) => change(r.i, { sort_order: e.target.value })} />
            ),
          },
          ...(canManage
            ? [
                {
                  key: 'remove',
                  header: 'Remove',
                  hideHeader: true,
                  cell: (r: { i: number }) => (
                    <Button size="sm" variant="ghost" aria-label={`Remove detail ${n(r.i)}`} onClick={() => setRows(list.filter((_, j) => j !== r.i))}>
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
          <Button size="sm" icon="plus" onClick={() => setRows([...list, { label: '', detail_type: 'text', required: false, sort_order: '' }])}>
            Add a detail
          </Button>
          <Button size="sm" busy={save.isPending} onClick={() => save.mutate()}>
            Save required details
          </Button>
        </div>
      ) : null}
    </section>
  )
}
