import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions, SubText } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { Badge, Note, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { Tabs } from '../../components/ui/Tabs'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { PERMISSION as APPOINTMENT } from '../appointments/appointmentsApi'
import { useDebounced } from '../reception/receptionApi'
import { AddFollowUpDialog } from './AddFollowUpDialog'
import { FollowUpDialogs, type Action } from './FollowUpDialogs'
import { FollowUpActions, LastCall, StatusBadge } from './followUpParts'
import {
  bookFor, callTarget, closedText, PERMISSION, TAB_LABEL, TABS, useFollowUpList, who, whatText,
  type Counts, type FollowUp, type MissedRow, type Order, type SessionRow, type Tab,
} from './followupsApi'

// Reception › Follow-ups (prototype PAGES.followups; REQ-FUP-001 to 006; Master PRD F-16-T04): the lists Due, Overdue,
// Missed appointments and Sessions not booked, with counts, search, paging and the call actions. Every action is
// checked again by the server; the buttons here follow the user's rights.

const UNIT: Record<Tab, [string, string]> = {
  due: ['follow-up', 'follow-ups'],
  overdue: ['follow-up', 'follow-ups'],
  missed: ['appointment', 'appointments'],
  sessions: ['treatment', 'treatments'],
  closed: ['follow-up', 'follow-ups'],
}
const EMPTY: Record<Tab, string> = {
  due: 'Nothing is due. All caught up.',
  overdue: 'Nothing is overdue. All caught up.',
  missed: 'Nothing was missed, or each one has been rebooked or closed.',
  sessions: 'Every active treatment has its next session booked, or no session is left.',
  closed: 'No follow-up has been closed.',
}

export function FollowUpsPage() {
  const { can } = useAuth()
  const [params] = useSearchParams()
  const tab = TABS.find((t) => t === params.get('tab')) ?? 'due'
  const [text, setText] = useState('')
  const [order, setOrder] = useState<Order>('due')
  // A page number belongs to the tab it was chosen on: another tab starts at page 1.
  const [paged, setPaged] = useState<{ tab: Tab; page: number }>({ tab, page: 1 })
  const page = paged.tab === tab ? paged.page : 1
  const [action, setAction] = useState<Action | null>(null)
  const [adding, setAdding] = useState(false)
  const [flash, setFlash] = useState<string | null>(null)
  const q = useDebounced(text.trim())
  const list = useFollowUpList<FollowUp | MissedRow | SessionRow>(tab, q, page, order)
  const counts: Counts | undefined = list.data?.counts
  const canManage = can(PERMISSION.manage)
  const canBook = canManage && can(PERMISSION.book)
  const change = (apply: () => void) => {
    apply()
    setPaged({ tab, page: 1 })
  }
  const done = (message: string) => {
    setAction(null)
    setAdding(false)
    setFlash(message)
  }
  const rows = list.data?.items ?? []
  const followUps = tab === 'due' || tab === 'overdue' || tab === 'closed' ? (rows as FollowUp[]) : undefined
  const open = (a: Action) => {
    setFlash(null)
    setAction(a)
  }

  return (
    <>
      <PageHeader
        title="Follow-ups"
        description="From doctors, procedure staff and the desk, across every active treatment"
        actions={
          can(PERMISSION.create) ? (
            <Button
              variant="primary"
              onClick={() => {
                setFlash(null)
                setAdding(true)
              }}
            >
              Add follow-up
            </Button>
          ) : undefined
        }
      />
      <Tabs
        label="Follow-up lists"
        current={tab}
        items={TABS.map((t) => ({ key: t, label: TAB_LABEL[t], count: counts?.[t], to: t === 'due' ? '/reception/followups' : `/reception/followups?tab=${t}` }))}
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      <Card>
        {tab === 'closed' ? null : (
        <CardBody>
          <Select
            label="Order by"
            value={order}
            onChange={(e) => change(() => setOrder(e.target.value as Order))}
            options={[
              { value: 'due', label: tab === 'missed' ? 'Appointment date' : tab === 'sessions' ? 'Start date' : 'Due date' },
              { value: 'next_call', label: 'Next call date' },
            ]}
          />
        </CardBody>
        )}
        <FilterBar
          searchLabel="Search patient, number or mobile"
          search={text}
          onSearch={(v) => change(() => setText(v))}
          shown={list.data?.total ?? 0}
          unit={UNIT[tab]}
        />
        {list.isPending ? (
          <LoadingState label="Loading the follow-ups…" />
        ) : list.isError ? (
          <ErrorState title="The follow-ups could not be loaded" message={list.error.message} onRetry={() => void list.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState title="Nothing here" icon="check">
            {q ? 'No entry matches the search.' : EMPTY[tab]}
          </EmptyState>
        ) : (
          <>
            {followUps && tab === 'closed' ? (
              <ClosedTable
                rows={followUps}
                canManage={canManage}
                canCalls={can(PERMISSION.view)}
                onCalls={(r) => open({ kind: 'calls', target: callTarget('follow_up', r.id, r.patient_name) })}
                onReopen={(r) => open({ kind: 'reopen', row: r })}
              />
            ) : followUps ? (
              <FollowUpTable
                tab={tab}
                rows={followUps}
                canManage={canManage}
                canBook={canBook}
                onCall={(r) => open({ kind: 'call', target: callTarget('follow_up', r.id, r.patient_name) })}
                onCalls={(r) => open({ kind: 'calls', target: callTarget('follow_up', r.id, r.patient_name) })}
                onBook={(r) => open({ kind: 'book', prefill: bookFor(r) })}
                onClose={(r) => open({ kind: 'close', row: r })}
              />
            ) : tab === 'missed' ? (
              <MissedTable rows={rows as MissedRow[]} canManage={canManage} canBook={can(APPOINTMENT.manage)} onOpen={open} />
            ) : (
              <SessionsTable rows={rows as SessionRow[]} canManage={canManage} canBook={can(APPOINTMENT.manage)} onOpen={open} />
            )}
            {list.data && list.data.total > list.data.page_size ? (
              <Pager page={page} pageSize={list.data.page_size} total={list.data.total} onPage={(p) => setPaged({ tab, page: p })} unit={UNIT[tab]} />
            ) : null}
          </>
        )}
      </Card>
      {adding ? <AddFollowUpDialog onClose={() => setAdding(false)} onDone={done} /> : null}
      <FollowUpDialogs action={action} rows={followUps} onClose={() => setAction(null)} onDone={done} />
    </>
  )
}

function ClosedTable({
  rows, canManage, canCalls, onCalls, onReopen,
}: {
  rows: FollowUp[]
  canManage: boolean
  canCalls: boolean
  onCalls: (r: FollowUp) => void
  onReopen: (r: FollowUp) => void
}) {
  return (
    <DataTable
      label="Closed follow-ups"
      rows={rows}
      rowKey={(r) => r.id}
      columns={[
        {
          key: 'patient',
          header: 'Patient',
          cell: (r: FollowUp) => <NameCell name={r.patient_name ?? 'Patient'} sub={[r.patient_number, whatText(r)].filter(Boolean).join(' · ')} />,
        },
        { key: 'due', header: 'Was due', cell: (r: FollowUp) => formatDate(r.due_on) },
        {
          key: 'closed',
          header: 'Closed',
          cell: (r: FollowUp) => <SubText text={closedText(r) || '—'} sub={r.close_reason ? `Reason: ${r.close_reason}` : undefined} />,
        },
        {
          key: 'actions',
          header: 'Actions',
          hideHeader: true,
          align: 'right' as const,
          cell: (r: FollowUp) => (
            <RowActions>
              {canManage ? (
                <Button size="sm" variant="primary" aria-label={`Reopen ${who(r.patient_name)}`} onClick={() => onReopen(r)}>
                  Reopen
                </Button>
              ) : null}
              {canCalls ? (
                <Button size="sm" variant="ghost" aria-label={`Calls ${who(r.patient_name)}`} onClick={() => onCalls(r)}>
                  Calls
                </Button>
              ) : null}
            </RowActions>
          ),
        },
      ]}
    />
  )
}

function FollowUpTable({
  tab, rows, canManage, canBook, onCall, onCalls, onBook, onClose,
}: {
  tab: Tab
  rows: FollowUp[]
  canManage: boolean
  canBook: boolean
  onCall: (r: FollowUp) => void
  onCalls: (r: FollowUp) => void
  onBook: (r: FollowUp) => void
  onClose: (r: FollowUp) => void
}) {
  return (
    <DataTable
      label={`${TAB_LABEL[tab]} follow-ups`}
      rows={rows}
      rowKey={(r) => r.id}
      columns={[
        {
          key: 'patient',
          header: 'Patient',
          cell: (r: FollowUp) => <NameCell name={r.patient_name ?? 'Patient'} sub={[r.patient_number, whatText(r)].filter(Boolean).join(' · ')} />,
        },
        { key: 'due', header: 'Due', cell: (r: FollowUp) => <SubText narrow text={formatDate(r.due_on)} sub={r.from ? `from ${r.from}` : undefined} /> },
        {
          key: 'status',
          header: 'Status',
          cell: (r: FollowUp) => <SubText narrow text={<StatusBadge status={r.status} />} sub={<LastCall call={r.last_call} />} />,
        },
        {
          key: 'actions',
          header: 'Actions',
          hideHeader: true,
          align: 'right' as const,
          cell: (r: FollowUp) => (
            <FollowUpActions
              row={r}
              canManage={canManage}
              canBook={canBook}
              canCalls
              onCall={() => onCall(r)}
              onCalls={() => onCalls(r)}
              onBook={() => onBook(r)}
              onClose={() => onClose(r)}
            />
          ),
        },
      ]}
    />
  )
}

function MissedTable({ rows, canManage, canBook, onOpen }: { rows: MissedRow[]; canManage: boolean; canBook: boolean; onOpen: (a: Action) => void }) {
  return (
    <DataTable
      label="Missed appointments"
      rows={rows}
      rowKey={(a) => a.id}
      columns={[
        {
          key: 'patient',
          header: 'Patient',
          cell: (a: MissedRow) => (
            <NameCell name={a.patient_name ?? 'Patient'} sub={[a.patient_number, a.appointment_type, a.journey?.label].filter(Boolean).join(' · ')} />
          ),
        },
        { key: 'when', header: 'Date and time', cell: (a: MissedRow) => <SubText narrow text={`${formatDate(a.local_date)} ${a.start}`} sub={a.doctor} /> },
        {
          key: 'status',
          header: 'Status',
          cell: (a: MissedRow) => (
            <SubText
              narrow
              text={
                <span className="flex flex-wrap items-center gap-2">
                  <Badge tone="rose">Missed</Badge>
                  <FollowUpMark followUpId={a.follow_up_id} />
                </span>
              }
              sub={<LastCall call={a.last_call} />}
            />
          ),
        },
        {
          key: 'actions',
          header: 'Actions',
          hideHeader: true,
          align: 'right' as const,
          cell: (a: MissedRow) => (
            <RowActions>
              {canBook && a.patient_id !== null ? (
                <Button
                  size="sm"
                  variant="primary"
                  aria-label={`Rebook ${who(a.patient_name)}`}
                  onClick={() =>
                    onOpen({
                      kind: 'book',
                      prefill: {
                        branchId: a.branch_id,
                        doctorId: a.doctor_id,
                        typeId: a.appointment_type_id,
                        journeyId: a.journey_id ?? undefined,
                        rebook: {
                          appointmentId: a.id,
                          patient: { id: a.patient_id!, patient_number: a.patient_number ?? '', full_name: a.patient_name ?? '', mobile: a.mobile },
                        },
                      },
                    })
                  }
                >
                  Rebook
                </Button>
              ) : null}
              {canManage ? (
                <Button size="sm" aria-label={`Log call ${who(a.patient_name)}`} onClick={() => onOpen({ kind: 'call', target: callTarget('appointment', a.id, a.patient_name) })}>
                  Log call
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" aria-label={`Calls ${who(a.patient_name)}`} onClick={() => onOpen({ kind: 'calls', target: callTarget('appointment', a.id, a.patient_name) })}>
                Calls
              </Button>
            </RowActions>
          ),
        },
      ]}
    />
  )
}

const sessionText = (s: SessionRow) =>
  s.planned === null ? `${s.completed} ${s.completed === 1 ? 'session' : 'sessions'} done` : `${s.completed} of ${s.planned} ${s.planned === 1 ? 'session' : 'sessions'}`

function SessionsTable({ rows, canManage, canBook, onOpen }: { rows: SessionRow[]; canManage: boolean; canBook: boolean; onOpen: (a: Action) => void }) {
  return (
    <DataTable
      label="Sessions not booked"
      rows={rows}
      rowKey={(s) => s.id}
      columns={[
        {
          key: 'patient',
          header: 'Patient',
          cell: (s: SessionRow) => <NameCell name={s.patient_name ?? 'Patient'} sub={[s.patient_number, s.journey.label].filter(Boolean).join(' · ')} />,
        },
        {
          key: 'progress',
          header: 'Progress',
          cell: (s: SessionRow) =>
            s.planned !== null ? <ProgressBar name={`Progress of ${who(s.patient_name)}`} value={s.completed} max={s.planned} label={sessionText(s)} /> : sessionText(s),
        },
        { key: 'call', header: 'Last call', cell: (s: SessionRow) => <LastCall call={s.last_call} /> },
        {
          key: 'actions',
          header: 'Actions',
          hideHeader: true,
          align: 'right' as const,
          cell: (s: SessionRow) => (
            <RowActions>
              {canBook && s.patient_id !== null ? (
                <Button
                  size="sm"
                  variant="primary"
                  aria-label={`Book session ${who(s.patient_name)}`}
                  onClick={() =>
                    onOpen({
                      kind: 'book',
                      prefill: {
                        journeyId: s.id,
                        preferSession: true,
                        patient: { id: s.patient_id!, patient_number: s.patient_number ?? '', full_name: s.patient_name ?? '', mobile: s.mobile },
                      },
                    })
                  }
                >
                  Book session
                </Button>
              ) : null}
              {canManage ? (
                <Button size="sm" aria-label={`Log call ${who(s.patient_name)}`} onClick={() => onOpen({ kind: 'call', target: callTarget('journey', s.id, s.patient_name) })}>
                  Log call
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" aria-label={`Calls ${who(s.patient_name)}`} onClick={() => onOpen({ kind: 'calls', target: callTarget('journey', s.id, s.patient_name) })}>
                Calls
              </Button>
            </RowActions>
          ),
        },
      ]}
    />
  )
}
