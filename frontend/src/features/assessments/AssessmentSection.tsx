import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Panel } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { Detail, DetailList, SummaryBox } from '../../components/ui/Detail'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { api, ApiError } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { useRequestId } from '../reception/idempotency'
import { errorText, keys, KIND_LABEL, namedText, usePatientAssessments, type Named, type NamedFields, type Panel as PanelData, type PanelVisit, type Summary } from './assessmentsApi'

/** The Assessment section of the Reception patient panel (PRD #70 req. 5, 8, 9; D-05, D-06; AC-ASM-01, AC-ASM-02). Per
 *  visit today: "Assessment not done" with Fill assessment (or, for a returning patient, No change and Update), or the
 *  done status with View. Nothing else on the panel depends on it. The doctor sees and updates the assessment here
 *  until F-09. Shown with assessments.view. */
export function AssessmentSection({ patientId }: { patientId: number }) {
  const [page, setPage] = useState(1)
  const panel = usePatientAssessments(patientId, page)
  return (
    <section aria-label="Assessment" className="flex flex-col gap-2">
      <h3>Initial assessment</h3>
      {panel.isPending ? (
        <LoadingState label="Loading the assessment…" />
      ) : panel.isError ? (
        <ErrorState title="The assessment could not be loaded" message={panel.error.message} onRetry={() => void panel.refetch()} />
      ) : (
        <PanelBody patientId={patientId} panel={panel.data} page={page} onPage={setPage} />
      )}
    </section>
  )
}

const list = (values: Named[]) => (values.length === 0 ? null : values.map(namedText).join(', '))

function PanelBody({ patientId, panel, page, onPage }: { patientId: number; panel: PanelData; page: number; onPage: (page: number) => void }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const requestId = useRequestId()
  const [refusal, setRefusal] = useState<string | null>(null)
  const latest = panel.latest
  const carry = useMutation({
    mutationFn: (body: { visit_id: number; from_assessment_id: number }) =>
      api('/assessments/carry-forward', { json: body, idempotencyKey: requestId.idFor(body) }),
    onSuccess: async () => {
      setRefusal(null)
      requestId.forget()
      await client.invalidateQueries({ queryKey: keys.all })
    },
    onError: (err) => setRefusal(err instanceof ApiError && err.code === 'carry_forward_inactive_values' ? `${err.message} Choose Update to start from the last answers and change what is no longer in use.` : errorText(err)),
  })
  const shown = latest !== null && !panel.visits.some((v) => v.assessment?.id === latest.id)
  const empty = panel.visits.length === 0 && latest === null && panel.items.length === 0
  return (
    <>
      {panel.suggest_update ? <Note tone="info">A new treatment journey has started since the last assessment. Consider Update.</Note> : null}
      {refusal ? <Note tone="error">{refusal}</Note> : null}
      {empty ? (
        <EmptyState title="No assessment yet" icon="file">
          No open visit today. Open a visit for the patient, then fill the assessment.
        </EmptyState>
      ) : (
        <>
          {panel.visits.length === 0 ? <Hint>No open visit today. An assessment is filled on today’s visit.</Hint> : null}
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {panel.visits.map((v) => (
              <li key={v.visit_id}>
                <VisitRow
                  visit={v}
                  hasLast={latest !== null}
                  busy={carry.isPending}
                  onFill={() => navigate(`/reception/patients/${patientId}/assessment?visit=${v.visit_id}`)}
                  onUpdate={() => navigate(`/reception/patients/${patientId}/assessment?visit=${v.visit_id}&from=${latest?.id}`)}
                  onNoChange={() => latest && carry.mutate({ visit_id: v.visit_id, from_assessment_id: latest.id })}
                  onView={(id) => navigate(`/reception/assessments/${id}`)}
                />
              </li>
            ))}
          </ul>
          {shown && latest ? <LastAssessment latest={latest} onView={() => navigate(`/reception/assessments/${latest.id}`)} /> : null}
          {panel.items.length > 1 ? (
            <Panel>
              <DataTable
                label="Assessments"
                rows={panel.items}
                rowKey={(a) => a.id}
                columns={[
                  { key: 'date', header: 'Filled', cell: (a) => formatDateTime(a.filled_at) },
                  { key: 'visit', header: 'Visit', cell: (a) => a.visit_number ?? '—' },
                  { key: 'version', header: 'Version', cell: (a) => `${a.number} · ${KIND_LABEL[a.kind]}` },
                  { key: 'by', header: 'By', cell: (a) => a.filled_by_name ?? '—' },
                  { key: 'open', header: 'View', hideHeader: true, cell: (a) => <ViewButton onClick={() => navigate(`/reception/assessments/${a.id}`)} /> },
                ]}
              />
              {panel.total > panel.page_size ? <Pager page={page} pageSize={panel.page_size} total={panel.total} onPage={onPage} unit={['assessment', 'assessments']} /> : null}
            </Panel>
          ) : null}
        </>
      )}
    </>
  )
}

function ViewButton({ onClick }: { onClick: () => void }) {
  return (
    <Button size="sm" onClick={onClick}>
      View
    </Button>
  )
}

/** "version 2 · by Dr. X · 19 Dec 2026, 11:30 am". */
const statusText = (a: Summary) => `version ${a.number} · by ${a.filled_by_name ?? 'unknown'} · ${formatDateTime(a.filled_at)}`

function VisitRow({
  visit, hasLast, busy, onFill, onUpdate, onNoChange, onView,
}: {
  visit: PanelVisit
  hasLast: boolean
  busy: boolean
  onFill: () => void
  onUpdate: () => void
  onNoChange: () => void
  onView: (id: number) => void
}) {
  const done = visit.status === 'done' && visit.assessment !== null
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <span>{`Visit ${visit.visit_number}${visit.doctor ? ` · ${visit.doctor}` : ''}`}</span>
      {done && visit.assessment ? (
        <>
          <Badge tone="green">Assessment done</Badge>
          <Hint>{statusText(visit.assessment)}</Hint>
          <ViewButton onClick={() => onView(visit.assessment!.id)} />
        </>
      ) : (
        <>
          <Badge tone="amber">Assessment not done</Badge>
          {visit.can_fill && hasLast ? (
            <>
              <Button size="sm" variant="primary" busy={busy} onClick={onNoChange}>
                No change
              </Button>
              <Button size="sm" onClick={onUpdate}>
                Update
              </Button>
            </>
          ) : null}
          {visit.can_fill && !hasLast ? (
            <Button size="sm" variant="primary" onClick={onFill}>
              Fill assessment
            </Button>
          ) : null}
        </>
      )}
    </div>
  )
}

function LastAssessment({ latest, onView }: { latest: Summary & NamedFields; onView: () => void }) {
  return (
    <SummaryBox label="Last assessment">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <b>Last assessment</b>
        <Hint>
          {`Filled ${formatDateTime(latest.filled_at)} by ${latest.filled_by_name ?? 'unknown'}${latest.visit_number ? ` · visit ${latest.visit_number}` : ''}`}
        </Hint>
      </div>
      <DetailList>
        <Detail label="Main reason">{latest.primary_concern ? namedText(latest.primary_concern) : null}</Detail>
        <Detail label="Other concerns">{list(latest.secondary_concerns)}</Detail>
        <Detail label="Treatments of interest">{list(latest.treatment_interests)}</Detail>
        <Detail label="Areas of concern">{list(latest.areas)}</Detail>
      </DetailList>
      <div className="mt-2">
        <ViewButton onClick={onView} />
      </div>
    </SummaryBox>
  )
}
