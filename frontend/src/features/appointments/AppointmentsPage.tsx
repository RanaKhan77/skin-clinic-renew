import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Note, PageHeader } from '../../components/ui/Misc'
import { Tabs } from '../../components/ui/Tabs'
import { TextField } from '../../components/ui/TextField'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { OpSlipDialog } from '../reception/OpSlip'
import type { Slip } from '../reception/receptionApi'
import { AppointmentDialog, type AppointmentMode } from './AppointmentDialog'
import { addDays, PERMISSION, useDay, type Appointment } from './appointmentsApi'
import { ArrivedTab } from './ArrivedTab'
import { AttentionTab } from './AttentionTab'
import { BookingDialog, type BookPrefill } from './BookingDialog'
import { DayTab } from './DayTab'
import { MissedTab } from './MissedTab'
import { ScheduleTab } from './ScheduleTab'

// Reception › Appointments (prototype page "appointments"; PRD #55 req. 20; Master PRD F-08-T05):
// the day view with one column per doctor, and the lists that go with it. Every action is checked
// again by the server; here the buttons only follow the permissions.

const TABS = [
  { key: 'day', label: 'Day' },
  { key: 'arrived', label: 'Arrived today' },
  { key: 'missed', label: 'Missed' },
  { key: 'attention', label: 'Needs attention' },
  { key: 'schedule', label: 'Holidays and leave' },
]

type Open =
  | { kind: 'book'; prefill: BookPrefill }
  | { kind: 'appointment'; appointment: Appointment; mode: AppointmentMode }
  | { kind: 'slip'; slip: Slip }
  | null

export function AppointmentsPage() {
  const { can } = useAuth()
  const canManage = can(PERMISSION.manage)
  const [params] = useSearchParams()
  const tab = TABS.find((t) => t.key === params.get('tab'))?.key ?? 'day'
  const [date, setDate] = useState<string | null>(null)
  const [open, setOpen] = useState<Open>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const day = useDay(date, tab === 'day')
  const shown = date ?? day.data?.today ?? ''

  const done = (text: string) => {
    setOpen(null)
    setFlash(text)
  }
  const book = (prefill: BookPrefill) => {
    setFlash(null)
    setOpen({ kind: 'book', prefill })
  }
  const openAppointment = (appointment: Appointment, mode: AppointmentMode = 'view') => {
    setFlash(null)
    setOpen({ kind: 'appointment', appointment, mode })
  }
  const move = (days: number) => day.data && setDate(addDays(date ?? day.data.today, days))

  return (
    <>
      <PageHeader
        title="Appointments"
        description={`${shown ? `${formatDate(shown)} · ` : ''}Click a free slot to book, or a booking to change it.`}
        actions={
          tab === 'day' ? (
            <>
              <Button size="sm" disabled={!day.data} onClick={() => move(-1)}>
                <span aria-hidden="true">‹</span> Previous day
              </Button>
              <Button size="sm" disabled={!day.data} onClick={() => setDate(null)}>
                Today
              </Button>
              <Button size="sm" disabled={!day.data} onClick={() => move(1)}>
                Next day <span aria-hidden="true">›</span>
              </Button>
              <TextField label="Date" hideLabel type="date" value={shown} onChange={(e) => e.target.value && setDate(e.target.value)} />
            </>
          ) : undefined
        }
      />
      <Tabs label="Appointment views" current={tab} items={TABS.map((t) => ({ key: t.key, label: t.label, to: t.key === 'day' ? '/reception/appointments' : `/reception/appointments?tab=${t.key}` }))} />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      {tab === 'day' ? (
        <>
          <DayTab query={day} canManage={canManage} onBook={book} onOpen={(a) => openAppointment(a)} />
        </>
      ) : null}
      {tab === 'arrived' ? <ArrivedTab /> : null}
      {tab === 'missed' ? <MissedTab canManage={canManage} onRebook={book} onDone={setFlash} /> : null}
      {tab === 'attention' ? <AttentionTab canManage={canManage} onOpen={openAppointment} /> : null}
      {tab === 'schedule' ? <ScheduleTab canSchedule={can(PERMISSION.schedule)} onDone={setFlash} /> : null}
      {open?.kind === 'book' ? (
        <BookingDialog prefill={open.prefill} onClose={() => setOpen(null)} onBooked={done} onSlip={(slip) => setOpen({ kind: 'slip', slip })} />
      ) : null}
      {open?.kind === 'appointment' ? (
        <AppointmentDialog
          appointment={open.appointment}
          initialMode={open.mode}
          onClose={() => setOpen(null)}
          onDone={done}
          onSlip={(slip) => setOpen({ kind: 'slip', slip })}
        />
      ) : null}
      {open?.kind === 'slip' ? <OpSlipDialog slip={open.slip} onClose={() => setOpen(null)} /> : null}
    </>
  )
}
