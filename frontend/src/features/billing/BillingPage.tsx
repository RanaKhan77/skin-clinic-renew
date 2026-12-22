import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { AmountList, AmountRow } from '../../components/ui/Detail'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { DataTable, RowActions, SubText, type Column } from '../../components/ui/DataTable'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { Tabs } from '../../components/ui/Tabs'
import { TextField } from '../../components/ui/TextField'
import { useAuth } from '../../lib/authContext'
import { formatTime } from '../../lib/format'
import { chargeNote, useReceptionOptions } from '../reception/receptionApi'
import { errorText, keys, useBills, useDay, useOutstanding, useVisitsToBill, type VisitRow } from './billingApi'
import { rupees } from '../../lib/money'
import { BillsTable, StatusBadge } from './parts'
import { useWrite } from './useWrite'

// Reception > Billing (PRD #95 req. 2, 3, 11, 22; prototype PAGES.billing): visits to bill, today's bills, the outstanding
// list and every bill, with the day's collections beside them. The server decides what is due and what may be done.

const TABS = [
  { key: 'tobill', label: 'To bill' },
  { key: 'today', label: 'Today' },
  { key: 'outstanding', label: 'Outstanding' },
  { key: 'all', label: 'All' },
]

export function BillingPage() {
  const [params] = useSearchParams()
  const tab = TABS.find((t) => t.key === params.get('tab'))?.key ?? 'tobill'
  return (
    <>
      <PageHeader title="Billing" description="Consultation and procedure bills, what is outstanding, and today's collections" />
      <Tabs label="Billing sections" current={tab} items={TABS.map((t) => ({ ...t, to: `/reception/billing?tab=${t.key}` }))} />
      <div className="grid gap-[18px] md:grid-cols-[minmax(0,1fr)_320px]">
        <Card>{tab === 'tobill' ? <ToBill /> : tab === 'outstanding' ? <Outstanding /> : <BillList tab={tab === 'today' ? 'today' : 'all'} />}</Card>
        <TodayByMode />
      </div>
    </>
  )
}

function ToBill() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const client = useQueryClient()
  const write = useWrite()
  const [page, setPage] = useState(1)
  const visits = useVisitsToBill(null, page)
  const create = useMutation({
    mutationFn: (visitId: number) => write.send<{ id: number }>('POST', '/billing/bills/consultation', { visit_id: visitId }),
    onSuccess: (out) => {
      void client.invalidateQueries({ queryKey: keys.all })
      void navigate(`/reception/billing/bills/${out.id}`)
    },
  })
  if (visits.isPending) return <LoadingState label="Loading visits…" />
  if (visits.isError) return <ErrorState message={visits.error.message} onRetry={() => void visits.refetch()} />
  const day = visits.data.date
  const canCreate = can('billing.create')
  const columns: Column<VisitRow>[] = [
    {
      key: 'visit',
      header: 'Visit',
      cell: (v) => (
        <SubText
          text={
            <>
              <b>{v.visit_number}</b> · {v.patient.full_name}
            </>
          }
          sub={`${v.patient.patient_number} · ${formatTime(v.visited_at)} · ${v.doctor.name}`}
        />
      ),
    },
    {
      key: 'due',
      header: 'Charges due',
      cell: (v) => (
        <AmountList>
          <AmountRow label="Registration fee" note={chargeNote(v.registration_fee_note)}>
            {rupees(v.registration_fee_due)}
          </AmountRow>
          <AmountRow label="Consultation charge" note={chargeNote(v.consultation_fee_note)}>
            {rupees(v.consultation_fee_due)}
          </AmountRow>
        </AmountList>
      ),
    },
    {
      key: 'bills',
      header: 'Bills',
      cell: (v) =>
        v.bills.length === 0 ? (
          <Hint>No bill yet</Hint>
        ) : (
          <div className="flex flex-col gap-1">
            {v.bills.map((b) => (
              <span key={b.id}>
                <Link to={`/reception/billing/bills/${b.id}`}>{b.bill_number}</Link> <StatusBadge status={b.status} />
              </span>
            ))}
          </div>
        ),
    },
    {
      key: 'actions',
      header: 'Actions',
      hideHeader: true,
      cell: (v) =>
        canCreate ? (
          <RowActions wrap>
            {v.to_bill ? (
              <Button size="sm" variant="primary" aria-label={`Create consultation bill for ${v.patient.full_name}`} busy={create.isPending && create.variables === v.id} onClick={() => create.mutate(v.id)}>
                Create consultation bill
              </Button>
            ) : null}
            <Button size="sm" aria-label={`New procedure bill for ${v.patient.full_name}`} onClick={() => void navigate(`/reception/billing/new?visit=${v.id}&date=${day}`)}>
              New procedure bill
            </Button>
          </RowActions>
        ) : null,
    },
  ]
  return (
    <>
      {create.isError ? <Note tone="error">{errorText(create.error)}</Note> : null}
      {visits.data.items.length === 0 ? (
        <EmptyState title="No visits to bill" icon="bill">
          Visits opened today appear here.
        </EmptyState>
      ) : (
        <>
          <DataTable label="Visits to bill" rows={visits.data.items} rowKey={(v) => v.id} columns={columns} />
          {visits.data.total > visits.data.page_size ? <Pager page={page} pageSize={visits.data.page_size} total={visits.data.total} onPage={setPage} unit={['visit', 'visits']} /> : null}
        </>
      )}
    </>
  )
}

function BillList({ tab }: { tab: 'today' | 'all' }) {
  const [page, setPage] = useState(1)
  const bills = useBills(tab, page)
  if (bills.isPending) return <LoadingState label="Loading bills…" />
  if (bills.isError) return <ErrorState message={bills.error.message} onRetry={() => void bills.refetch()} />
  if (bills.data.items.length === 0)
    return (
      <EmptyState title="No bills found" icon="bill">
        {tab === 'today' ? 'Bills made today appear here.' : 'Bills appear here once they are made.'}
      </EmptyState>
    )
  return (
    <>
      <BillsTable label="Bills" rows={bills.data.items} />
      {bills.data.total > bills.data.page_size ? <Pager page={page} pageSize={bills.data.page_size} total={bills.data.total} onPage={setPage} unit={['bill', 'bills']} /> : null}
    </>
  )
}

function Outstanding() {
  const [page, setPage] = useState(1)
  const [doctor, setDoctor] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const options = useReceptionOptions()
  const list = useOutstanding({ doctor_id: doctor ? Number(doctor) : null, from, to, page })
  const reset = (set: (v: string) => void) => (v: string) => {
    set(v)
    setPage(1)
  }
  return (
    <>
      <CardBody>
        <div className="flex flex-wrap items-end gap-3">
        <Select
          label="Doctor"
          value={doctor}
          onChange={(e) => reset(setDoctor)(e.target.value)}
          options={[{ value: '', label: 'All doctors' }, ...(options.data?.doctors ?? []).map((d) => ({ value: d.id, label: d.name }))]}
        />
        <TextField label="From" type="date" value={from} onChange={(e) => reset(setFrom)(e.target.value)} />
        <TextField label="To" type="date" value={to} onChange={(e) => reset(setTo)(e.target.value)} />
        </div>
      </CardBody>
      {list.isPending ? (
        <LoadingState label="Loading outstanding bills…" />
      ) : list.isError ? (
        <ErrorState message={list.error.message} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <EmptyState title="No outstanding bills" icon="bill">
          Unpaid and part-paid bills appear here.
        </EmptyState>
      ) : (
        <>
          {list.data.on_account.map((m) => (
            <CardBody key={m.patient_id}>
              <Note tone="info">{`On account: ${list.data.items.find((b) => b.patient.id === m.patient_id)?.patient.full_name ?? `patient ${m.patient_id}`} ${rupees(m.amount)}`}</Note>
            </CardBody>
          ))}
          <BillsTable label="Outstanding bills" rows={list.data.items} showReceived />
          {list.data.total > list.data.page_size ? <Pager page={page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} unit={['bill', 'bills']} /> : null}
        </>
      )}
    </>
  )
}

/** The aside of the prototype: today's collections by payment mode, from the day's figures. */
function TodayByMode() {
  const { can } = useAuth()
  const day = useDay(null, can('billing.view'))
  return (
    <Card aria-label="Today by payment mode">
      <CardHead title="Today by payment mode" />
      <CardBody>
        {day.isPending ? (
          <LoadingState label="Loading…" />
        ) : day.isError ? (
          <ErrorState message={day.error.message} onRetry={() => void day.refetch()} />
        ) : (
          <div className="flex flex-col gap-3">
            {day.data.by_mode.collections.length === 0 ? (
              <Hint>No payments yet.</Hint>
            ) : (
              <AmountList>
                {day.data.by_mode.collections.map((m) => (
                  <AmountRow key={m.payment_mode_id} label={m.mode}>
                    {rupees(m.amount)}
                  </AmountRow>
                ))}
              </AmountList>
            )}
            <AmountList>
              <AmountRow label="Collected">{rupees(day.data.collected)}</AmountRow>
            </AmountList>
            <Link to="/reception/day-close">Day close</Link>
          </div>
        )}
      </CardBody>
    </Card>
  )
}
