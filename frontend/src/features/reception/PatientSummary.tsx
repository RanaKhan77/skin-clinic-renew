import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Panel } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { Detail, DetailList } from '../../components/ui/Detail'
import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { Hint, Note } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate, formatDateTime } from '../../lib/format'
import { AssessmentSection } from '../assessments/AssessmentSection'
import { JourneysSection } from '../journeys/JourneysSection'
import { money } from '../masters/mastersApi'
import type { DialogState } from './ReceptionDialogs'
import {
  PERMISSION, refOf, useReceptionOptions, usePatientDetails, usePatientVisits,
  type PatientDetails,
} from './receptionApi'

// What reception sees of one patient from a search result or the list: the details, the opening
// balance, the initial assessment (F-07), the treatment journeys (F-10), the documents and the past visits (REQ-REG-005).
// Consultations join this panel when F-09 adds them; the full profile is F-18.

const ageText = (p: PatientDetails) =>
  p.age === null ? '—' : `${p.age} ${p.age === 1 ? 'year' : 'years'}${p.dob_is_estimated ? ' (estimated)' : ''}`

export function PatientSummary({ patientId, onOpen }: { patientId: number; onOpen: (state: DialogState) => void }) {
  const { can } = useAuth()
  const options = useReceptionOptions()
  const details = usePatientDetails(patientId)
  if (details.isPending) return <LoadingState label="Loading the details…" />
  if (details.isError) return <ErrorState message={details.error.message} onRetry={() => void details.refetch()} />
  const p = details.data
  const ref = refOf(p)
  const closed = p.closed_at !== null || p.closed_into !== null
  const canManage = can(PERMISSION.manage) && !closed
  const canClose = can(PERMISSION.close) && (closed || options.data?.close_duplicates === true)
  return (
    <div className="flex flex-col gap-4">
      {closed ? <ClosedNote p={p} /> : null}
      {p.closed_records.length > 0 ? (
        <Note tone="info">
          Closed into this record:{' '}
          {p.closed_records.map((r) => `${r.full_name} (${r.patient_number})`).join(', ')}.
        </Note>
      ) : null}
      {canManage || canClose ? (
        <div className="flex flex-wrap gap-2">
          {canManage ? (
            <>
              <Button variant="primary" size="sm" onClick={() => onOpen({ kind: 'visit', patient: ref })}>
                New visit
              </Button>
              <Button size="sm" onClick={() => onOpen({ kind: 'edit', patient: ref })}>
                Edit details
              </Button>
            </>
          ) : null}
          {canClose && !closed ? (
            <Button size="sm" variant="danger" onClick={() => onOpen({ kind: 'close', patient: ref })}>
              Close as duplicate
            </Button>
          ) : null}
          {canClose && closed ? (
            <Button size="sm" onClick={() => onOpen({ kind: 'reopen', patient: ref })}>
              Reopen
            </Button>
          ) : null}
        </div>
      ) : null}
      <DetailList>
        <Detail label="Patient number">{p.patient_number}</Detail>
        <Detail label="Age">{ageText(p)}</Detail>
        <Detail label="Gender">{p.gender}</Detail>
        <Detail label="Mobile">{p.mobile}</Detail>
        <Detail label="Alternate or emergency phone">{p.alternate_phone}</Detail>
        <Detail label="Email">{p.email}</Detail>
        <Detail label="Address" wide>
          {p.address}
        </Detail>
        <Detail label="Country">{p.country}</Detail>
        <Detail label="How they found us">{p.enquiry_source}</Detail>
        <Detail label="Referral agent">{p.referral_agent}</Detail>
        <Detail label="Referred by">{p.referred_by}</Detail>
        <Detail label="Comments" wide>
          {p.notes}
        </Detail>
        <Detail label="Registered">{formatDate(p.registered_at)}</Detail>
        <Detail label="Opening balance">{p.opening_balance === null ? null : money(p.opening_balance)}</Detail>
      </DetailList>
      {can('billing.view') ? <Link to={`/reception/patients/${p.id}/bills`}>Bills and payments</Link> : null}
      {can('assessments.view') ? <AssessmentSection patientId={p.id} /> : null}
      {can('journeys.view') ? <JourneysSection patientId={p.id} patientClosed={closed} /> : null}
      <Documents patientId={p.id} documents={p.documents} />
      <Visits patientId={p.id} />
    </div>
  )
}

/** Where a closed record points. When the server sends no link the kept record is not open to this
 *  user, for whatever reason (another branch, inactive, an outside location), so the note does not
 *  guess one (review #47 F3, Verify R8). */
function ClosedNote({ p }: { p: PatientDetails }) {
  return (
    <Note tone="info">
      {p.closed_into
        ? `Closed as a duplicate of ${p.closed_into.full_name} (${p.closed_into.patient_number}).`
        : 'Closed as a duplicate of a record you cannot open here.'}
      {p.closed_reason ? ` Reason: ${p.closed_reason}.` : ''} It stays readable but takes no new visits or edits.
    </Note>
  )
}

function Documents({ patientId, documents }: { patientId: number; documents: PatientDetails['documents'] }) {
  const [error, setError] = useState<string | null>(null)
  // A window opened after an awaited request is blocked as a pop-up, so it opens at the click, cut
  // off from this page, and is sent to the signed link when that arrives (Verify R9).
  const open = useMutation({
    mutationFn: ({ id }: { id: number; win: Window | null }) =>
      api<{ url: string }>(`/patients/${patientId}/documents/${id}/link`),
    onSuccess: (link, { win }) => {
      setError(null)
      if (win) win.location.href = link.url
      else window.open(link.url, '_blank', 'noopener')
    },
    onError: (err, { win }) => {
      win?.close()
      setError(err instanceof ApiError ? err.message : String(err))
    },
  })
  const openDocument = (id: number) => {
    const win = window.open('', '_blank')
    if (win) win.opener = null
    open.mutate({ id, win })
  }
  return (
    <section aria-label="Documents" className="flex flex-col gap-1.5">
      <h3>Documents</h3>
      {documents.length === 0 ? (
        <Hint>No documents on file.</Hint>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
          {documents.map((d) => {
            const title = d.title || d.document_type || 'Document'
            return (
              <li key={d.id} className="flex flex-wrap items-center gap-2">
                <span>{title}</span>
                <Hint>
                  {[d.document_type && d.title ? d.document_type : null, d.document_date ? formatDate(d.document_date) : null]
                    .filter(Boolean)
                    .join(' · ')}
                </Hint>
                <Button size="sm" aria-label={`Open ${title}`} busy={open.isPending && open.variables?.id === d.id} onClick={() => openDocument(d.id)}>
                  Open
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      {error ? <Note tone="error">{error}</Note> : null}
    </section>
  )
}

function Visits({ patientId }: { patientId: number }) {
  const [page, setPage] = useState(1)
  const visits = usePatientVisits(patientId, page)
  return (
    <section aria-label="Visits" className="flex flex-col gap-1.5">
      <h3>Past visits</h3>
      {visits.isPending ? (
        <LoadingState label="Loading the visits…" />
      ) : visits.isError ? (
        <ErrorState title="The visits could not be loaded" message={visits.error.message} onRetry={() => void visits.refetch()} />
      ) : visits.data.total === 0 ? (
        <EmptyState title="No visits yet" icon="cal">
          Visits appear here when they are opened.
        </EmptyState>
      ) : (
        <Panel>
          <DataTable
            label="Past visits"
            rows={visits.data.items}
            rowKey={(v) => v.id}
            columns={[
              { key: 'date', header: 'Date', cell: (v) => formatDateTime(v.visited_at) },
              { key: 'number', header: 'OP number', cell: (v) => v.visit_number },
              { key: 'doctor', header: 'Doctor', cell: (v) => v.doctor },
              { key: 'branch', header: 'Branch', cell: (v) => v.branch },
              {
                key: 'type',
                header: 'Visit type',
                cell: (v) => (
                  <span className="flex flex-wrap items-center gap-2">
                    {v.visit_type ?? '—'}
                    <FollowUpMark followUpId={v.follow_up_id} />
                  </span>
                ),
              },
            ]}
          />
          {visits.data.total > visits.data.page_size ? (
            <Pager page={page} pageSize={visits.data.page_size} total={visits.data.total} onPage={setPage} unit={['visit', 'visits']} />
          ) : null}
        </Panel>
      )}
    </section>
  )
}
