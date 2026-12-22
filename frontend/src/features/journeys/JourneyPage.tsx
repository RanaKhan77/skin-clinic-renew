import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead, Panel } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { Detail, DetailList } from '../../components/ui/Detail'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { Timeline } from '../../components/ui/Timeline'
import { useAuth } from '../../lib/authContext'
import { formatDate, formatDateTime } from '../../lib/format'
import { JourneyConsultations } from '../consultations/JourneyConsultations'
import { PERMISSION as CONSULTATION } from '../consultations/consultationsApi'
import { JourneyFollowUps } from '../followups/JourneyFollowUps'
import { PERMISSION as FOLLOW_UP } from '../followups/followupsApi'
import { ActionDialog } from './ActionDialog'
import { JourneyFormDialog } from './JourneyFormDialog'
import { AwaitingLine, StatusBadge } from './journeyParts'
import {
  journeyTitle, nextText, PERMISSION, progressText, useJourney, useJourneyOptions, useSessions, useTimeline,
  type Actions, type JourneyDetail, type JourneySession, type TimelineItem,
} from './journeysApi'
import { RecordSessionDialog } from './RecordSessionDialog'

// The journey view (PRD #62 req. 14; prototype .journey): header, the actions the user may take, the
// sessions, the notes and the timeline. Which buttons show comes from the server's ``actions``
// (permission, status and the switch), and the server refuses anyway (AC-TRT-02).

type Dialog =
  | { kind: 'edit' | 'hold' | 'resume' | 'complete' | 'discontinue' | 'reopen' | 'note' | 'record' }
  | { kind: 'mark' | 'undo'; session: JourneySession }
  | null

export function JourneyPage() {
  const id = Number(useParams().journeyId)
  const detail = useJourney(id)
  if (detail.isPending) return <LoadingState label="Loading the journey…" />
  if (detail.isError) return <ErrorState message={detail.error.message} onRetry={() => void detail.refetch()} />
  return <JourneyView id={id} detail={detail.data} />
}

function JourneyView({ id, detail }: { id: number; detail: JourneyDetail }) {
  const { can } = useAuth()
  const options = useJourneyOptions()
  const [dialog, setDialog] = useState<Dialog>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const j = detail.journey
  const a = detail.actions
  const p = j.progress
  const done = (text: string) => {
    setDialog(null)
    setFlash(text)
  }
  const buttons: [boolean, string, Dialog, 'primary' | 'danger' | 'default'][] = [
    [a.edit, 'Edit', { kind: 'edit' }, 'default'],
    [a.hold, 'Put on hold', { kind: 'hold' }, 'default'],
    [a.resume, 'Resume', { kind: 'resume' }, 'default'],
    [a.record_session, 'Record a session', { kind: 'record' }, 'default'],
    [a.add_note, 'Add note', { kind: 'note' }, 'default'],
    [a.complete, 'Complete', { kind: 'complete' }, 'primary'],
    [a.discontinue, 'Discontinue', { kind: 'discontinue' }, 'danger'],
    [a.reopen, 'Reopen', { kind: 'reopen' }, 'primary'],
  ]
  return (
    <>
      <PageHeader
        title={journeyTitle(j)}
        description={<Link to="/reception/treatments">All treatments</Link>}
        actions={buttons
          .filter(([shown]) => shown)
          .map(([, label, state, variant]) => (
            <Button key={label} variant={variant} onClick={() => setDialog(state)}>
              {label}
            </Button>
          ))}
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      {!j.writable ? <Note tone="info">Treatment journeys are switched off at this branch. Journeys can be read but not changed.</Note> : null}
      <Card>
        <CardBody>
          <DetailList>
            {detail.patient ? (
              <Detail label="Patient">
                <Link to="/reception/register">{detail.patient.name}</Link> · {detail.patient.number}
              </Detail>
            ) : null}
            <Detail label="Status">
              <StatusBadge status={j.status} label={j.status_label} />
            </Detail>
            <Detail label="Category">{j.treatment_category}</Detail>
            <Detail label="Treatment">{j.treatment}</Detail>
            <Detail label="Doctor">{j.doctor}</Detail>
            <Detail label="Start date">{formatDate(j.start_date)}</Detail>
            <Detail label="Progress" wide>
              {p.planned !== null ? <ProgressBar name="Journey progress" value={p.done} max={p.planned} label={progressText(p)} /> : progressText(p)}
              <AwaitingLine progress={p} />
            </Detail>
            <Detail label="Last visit">{p.last_visit ? formatDate(p.last_visit) : null}</Detail>
            <Detail label="Next visit">{nextText(j.status, p).replace(/^Next /, "")}</Detail>
            {j.closed_at ? <Detail label={`${j.status_label} on`}>{formatDate(j.closed_at)}</Detail> : null}
          </DetailList>
        </CardBody>
      </Card>
      {can(PERMISSION.sessionsView) ? <Sessions id={id} actions={a} onMark={(s) => setDialog({ kind: 'mark', session: s })} onUndo={(s) => setDialog({ kind: 'undo', session: s })} /> : null}
      {detail.notes ? <Notes notes={detail.notes} /> : null}
      {can(CONSULTATION.view) ? <JourneyConsultations journeyId={id} /> : null}
      {can(FOLLOW_UP.view) || can(FOLLOW_UP.create) ? (
        <JourneyFollowUps
          journeyId={id}
          patientId={j.patient_id}
          patientName={detail.patient?.name ?? null}
          journeyLabel={journeyTitle(j)}
          canAdd={j.status === 'active' && j.writable}
        />
      ) : null}
      <TimelineCard id={id} />
      {dialog ? <Dialogs dialog={dialog} id={id} detail={detail} today={options.data?.today ?? null} options={options.data} onClose={() => setDialog(null)} onDone={done} /> : null}
    </>
  )
}

function Sessions({ id, actions, onMark, onUndo }: { id: number; actions: Actions; onMark: (s: JourneySession) => void; onUndo: (s: JourneySession) => void }) {
  const sessions = useSessions(id, true)
  return (
    <Card>
      <CardHead title="Sessions" />
      {sessions.isPending ? (
        <LoadingState label="Loading the sessions…" />
      ) : sessions.isError ? (
        <ErrorState title="The sessions could not be loaded" message={sessions.error.message} onRetry={() => void sessions.refetch()} />
      ) : sessions.data.items.length === 0 ? (
        <EmptyState title="No sessions yet" icon="cal">
          A session appears when the patient arrives for a linked session appointment, or when the doctor records one.
        </EmptyState>
      ) : (
        <DataTable
          label="Sessions"
          rows={sessions.data.items}
          rowKey={(s) => s.id}
          muted={(s) => s.status === 'undone'}
          columns={[
            {
              key: 'session',
              header: 'Session',
              cell: (s: JourneySession) => (s.status === 'completed' ? `Session ${s.number}` : s.status === 'attended' ? 'Attended, awaiting completion' : 'Undone'),
            },
            { key: 'date', header: 'Date', cell: (s: JourneySession) => formatDate(s.session_date) },
            {
              key: 'source',
              header: 'Source',
              cell: (s: JourneySession) =>
                s.status === 'undone' && s.reason ? `Reason: ${s.reason}` : s.source === 'manual' ? 'Recorded without an appointment' : 'Appointment',
            },
            { key: 'by', header: 'Completed by', cell: (s: JourneySession) => s.completed_by_name },
            {
              key: 'actions',
              header: 'Actions',
              hideHeader: true,
              align: 'right' as const,
              cell: (s: JourneySession) =>
                s.status === 'attended' && actions.complete_session ? (
                  <Button size="sm" onClick={() => onMark(s)}>
                    Mark completed
                  </Button>
                ) : s.status === 'completed' && actions.undo_session ? (
                  <Button size="sm" onClick={() => onUndo(s)}>
                    Undo
                  </Button>
                ) : null,
            },
          ]}
        />
      )}
    </Card>
  )
}

const NOTE_KIND: Record<string, string> = { note: 'Note', outcome: 'Outcome', reopen: 'Reopened', session_undo: 'Session undone' }

function Notes({ notes }: { notes: NonNullable<JourneyDetail['notes']> }) {
  return (
    <Card aria-label="Notes">
      <CardHead title="Notes" />
      {notes.length === 0 ? (
        <EmptyState title="No notes yet" icon="file" />
      ) : (
        <CardBody>
          <ul className="m-0 flex list-none flex-col gap-3 p-0">
            {notes.map((n) => (
              <li key={n.id}>
                <b>{NOTE_KIND[n.kind] ?? n.kind}</b> · {formatDateTime(n.written_at)} · {n.author ?? 'System'}
                <p className="m-0 whitespace-pre-line">{n.text}</p>
              </li>
            ))}
          </ul>
        </CardBody>
      )}
    </Card>
  )
}

function timelineLabel(i: TimelineItem) {
  if (i.source === 'consultation' && i.consultation_id) return <Link to={`/doctor/consultations/${i.consultation_id}`}>{i.label}</Link>
  if (i.appointment) return `${i.label} · ${formatDate(i.appointment.date)} ${i.appointment.time}${i.appointment.type ? ` · ${i.appointment.type}` : ''}`
  return i.label
}

function TimelineCard({ id }: { id: number }) {
  const timeline = useTimeline(id)
  return (
    <Card>
      <CardHead title="Timeline" />
      {timeline.isPending ? (
        <LoadingState label="Loading the timeline…" />
      ) : timeline.isError ? (
        <ErrorState title="The timeline could not be loaded" message={timeline.error.message} onRetry={() => void timeline.refetch()} />
      ) : timeline.data.pages[0]?.items.length === 0 ? (
        <EmptyState title="Nothing on the timeline yet" icon="clock" />
      ) : (
        <CardBody>
          <Timeline
            label="Timeline"
            items={timeline.data.pages.flatMap((page) => page.items).map((i) => ({
              key: `${i.source}-${i.event_id}`,
              time: formatDateTime(i.at),
              label: timelineLabel(i),
              detail: i.user,
            }))}
          />
          {timeline.hasNextPage ? (
            <Button size="sm" busy={timeline.isFetchingNextPage} onClick={() => void timeline.fetchNextPage()}>
              Load more
            </Button>
          ) : null}
        </CardBody>
      )}
    </Card>
  )
}

function Dialogs({
  dialog, id, detail, today, options, onClose, onDone,
}: {
  dialog: NonNullable<Dialog>
  id: number
  detail: JourneyDetail
  today: string | null
  options: ReturnType<typeof useJourneyOptions>['data']
  onClose: () => void
  onDone: (text: string) => void
}) {
  const j = detail.journey
  const base = `/journeys/${id}`
  const v = j.version
  const awaiting = j.progress.attended
  switch (dialog.kind) {
    case 'edit':
      return options ? <JourneyFormDialog target={{ kind: 'edit', journey: j }} options={options} onClose={onClose} onDone={() => onDone('Journey saved.')} /> : null
    case 'record':
      return <RecordSessionDialog journeyId={id} today={today} onClose={onClose} onDone={() => onDone('Session recorded.')} />
    case 'hold':
      return (
        <ActionDialog title="Put journey on hold" confirm="Put on hold" path={`${base}/hold`} build={() => ({ version: v })} onClose={onClose} onDone={() => onDone('Journey put on hold.')}>
          <Hint>Scheduled appointments stay booked. No new appointment can be linked to the journey until it is resumed.</Hint>
        </ActionDialog>
      )
    case 'resume':
      return <ActionDialog title="Resume journey" confirm="Resume" path={`${base}/resume`} build={() => ({ version: v })} onClose={onClose} onDone={() => onDone('Journey resumed.')} />
    case 'complete':
    case 'discontinue': {
      const complete = dialog.kind === 'complete'
      return (
        <ActionDialog
          title={complete ? 'Complete journey' : 'Discontinue journey'}
          confirm={complete ? 'Complete journey' : 'Discontinue journey'}
          tone={complete ? 'primary' : 'danger'}
          path={`${base}/${dialog.kind}`}
          text={{ label: 'Outcome notes', field: 'notes', empty: 'Enter the outcome notes.', max: 2000, hint: 'How the course ended. It stays on the journey.' }}
          build={(notes) => ({ notes, version: v })}
          wide
          onClose={onClose}
          onDone={() => onDone(complete ? 'Journey completed.' : 'Journey discontinued.')}
        >
          {detail.scheduled.length > 0 ? (
            <div className="flex flex-col gap-2">
              <Note tone="warn">These appointments stay booked. Reschedule or cancel them on Appointments.</Note>
              <Panel>
                <DataTable
                  label="Scheduled appointments"
                  rows={detail.scheduled}
                  rowKey={(s) => s.id}
                  columns={[
                    { key: 'date', header: 'Date', cell: (s) => formatDate(s.date) },
                    { key: 'time', header: 'Time', cell: (s) => s.time },
                    { key: 'doctor', header: 'Doctor', cell: (s) => s.doctor },
                    { key: 'type', header: 'Type', cell: (s) => s.type },
                  ]}
                />
              </Panel>
            </div>
          ) : null}
          {awaiting > 0 ? (
            <Note tone="warn">
              {awaiting === 1 ? '1 attended session is' : `${awaiting} attended sessions are`} still awaiting completion. They count only once completed.
            </Note>
          ) : null}
        </ActionDialog>
      )
    }
    case 'reopen':
      return (
        <ActionDialog
          title="Reopen journey"
          confirm="Reopen journey"
          path={`${base}/reopen`}
          text={{ label: 'Reason', field: 'reason', empty: 'Enter the reason for reopening.', max: 500 }}
          build={(reason) => ({ reason, version: v })}
          onClose={onClose}
          onDone={() => onDone('Journey reopened.')}
        />
      )
    case 'note':
      return (
        <ActionDialog
          title="Add a note"
          confirm="Save note"
          path={`${base}/notes`}
          text={{ label: 'Note', field: 'text', empty: 'Enter the note.', max: 2000, hint: 'A note cannot be changed afterwards; a correction is a new note.' }}
          build={(text) => ({ text })}
          onClose={onClose}
          onDone={() => onDone('Note saved.')}
        />
      )
    case 'mark':
      return (
        <ActionDialog
          title="Mark session completed"
          confirm="Mark completed"
          path={`${base}/sessions/${dialog.session.id}/complete`}
          build={() => ({ version: dialog.session.version })}
          onClose={onClose}
          onDone={() => onDone('Session marked completed.')}
        >
          <Hint>The session of {formatDate(dialog.session.session_date)} counts toward progress once completed.</Hint>
        </ActionDialog>
      )
    case 'undo':
      return (
        <ActionDialog
          title="Undo completion"
          confirm="Undo completion"
          tone="danger"
          path={`${base}/sessions/${dialog.session.id}/undo`}
          text={{ label: 'Reason', field: 'reason', empty: 'Enter the reason for undoing.', max: 500 }}
          build={(reason) => ({ reason, version: dialog.session.version })}
          onClose={onClose}
          onDone={() => onDone('Completion undone.')}
        />
      )
  }
}
