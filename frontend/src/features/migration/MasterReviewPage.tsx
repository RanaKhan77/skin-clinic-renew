import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { DataTable, NameCell, SubText } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { Badge, Hint, Note, PageHeader } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { Tabs } from '../../components/ui/Tabs'
import { api, ApiError, newRequestId } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDateTime } from '../../lib/format'
import {
  MANAGE,
  migrationKeys,
  ruleText,
  useReview,
  type RunSummary,
  type Review,
  type Signoff,
} from './migrationApi'
import type { Tone } from '../../components/ui/Misc'
import { ValueMapTable } from './ValueMapTable'

// Admin › Migration › Master review (F-05-T4, Master PRD F-05-T07; PRD #36 req. 10 to 12; REQ-MD-004).
// The approved prototype has no migration screen, so the page is built from its Masters & pricing
// and Settings patterns: page head, cards, tables, status badges and tabs. One screen lists what
// the last trial or final run loaded, the values loaded inactive and why, the fields the clinic
// fills, the value maps and the seeded lists, and records the sign-off. Everything here is counts,
// record ids and master values, never a patient's name, phone number or clinical text. The server
// checks every action (inv#3); the screen hides what the user may not do.

const KIND_TEXT: Record<RunSummary['kind'], string> = { trial: 'Trial run', dry: 'Dry run', final: 'Final run' }
const STATUS: Record<RunSummary['status'], { label: string; tone: Tone }> = {
  running: { label: 'Running', tone: 'blue' },
  succeeded: { label: 'Succeeded', tone: 'green' },
  stopped: { label: 'Stopped', tone: 'rose' },
  failed: { label: 'Failed', tone: 'rose' },
  rolled_back: { label: 'Undone (dry run)', tone: 'grey' },
}

export function MasterReviewPage() {
  const review = useReview()
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title="Master review"
        description="Check what the migration loaded from the current application, fill the added fields, confirm the value maps and sign the review off."
      />
      {review.isPending ? (
        <Card>
          <LoadingState label="Loading the master review…" />
        </Card>
      ) : review.isError ? (
        <Card>
          <ErrorState message={review.error.message} onRetry={() => void review.refetch()} />
        </Card>
      ) : review.data.last_run === null ? (
        <Card>
          <EmptyState title="No migration run yet" icon="list">
            A migration run is started by the administrator on the server. Its result appears here for review.
          </EmptyState>
        </Card>
      ) : (
        <ReviewBody review={review.data} />
      )}
    </div>
  )
}

function ReviewBody({ review }: { review: Review }) {
  const { can } = useAuth()
  const run = review.last_run!
  return (
    <>
      <SignoffCard review={review} canSign={can(MANAGE)} />
      <LastRunCard run={run} />
      <MastersCard review={review} />
      <FieldsCard review={review} />
      <InactiveCard review={review} />
      <ValueMapsCard review={review} canChange={can(MANAGE)} />
      <SeededCard review={review} />
    </>
  )
}

// --- Sign-off -------------------------------------------------------------------------------------

function SignoffCard({ review, canSign }: { review: Review; canSign: boolean }) {
  const [asking, setAsking] = useState(false)
  const signoff = review.signoff
  const open = signoff.open
  return (
    <Card aria-labelledby="signoff-title">
      <CardHead
        id="signoff-title"
        title="Sign-off"
        actions={
          signoff.state === 'signed' ? (
            <Badge tone="green">Signed off</Badge>
          ) : (
            <Badge tone={signoff.state === 'cleared' ? 'amber' : 'grey'}>{signoff.state === 'cleared' ? 'Sign-off cleared' : 'Not signed off'}</Badge>
          )
        }
      />
      <CardBody className="flex flex-col gap-3">
        {signoff.state === 'signed' ? (
          <p className="m-0">
            Signed off by <b>{signoff.signed_by ?? 'a user'}</b>
            {signoff.signed_at ? ` on ${formatDateTime(signoff.signed_at)}` : ''}, for run {signoff.run_id}.
          </p>
        ) : null}
        {signoff.state === 'cleared' ? (
          <Note tone="warn">
            The sign-off by {signoff.signed_by ?? 'a user'}
            {signoff.signed_at ? ` on ${formatDateTime(signoff.signed_at)}` : ''} was cleared
            {signoff.cleared_at ? ` on ${formatDateTime(signoff.cleared_at)}` : ''}{' '}
            {signoff.cleared_by === 'run' ? 'because a later run changed a master' : 'because a value map was changed'}. Check the review and
            sign it off again.
          </Note>
        ) : null}
        {signoff.state !== 'signed' ? (
          signoff.complete ? (
            <Hint>Everything is filled in. Sign off when you have checked the lists below.</Hint>
          ) : (
            <Note tone="info">
              Not ready to sign off: {open.value_maps_without_target} value map {open.value_maps_without_target === 1 ? 'entry needs' : 'entries need'} a value
              and {open.required_fields} required {open.required_fields === 1 ? 'field is' : 'fields are'} still empty.
            </Note>
          )
        ) : null}
        {canSign && signoff.state !== 'signed' && review.review_run_id !== null ? (
          <div>
            <Button variant="primary" icon="check" disabled={!signoff.complete} onClick={() => setAsking(true)}>
              Sign off the review
            </Button>
          </div>
        ) : null}
      </CardBody>
      {asking && review.review_run_id !== null ? <SignoffDialog runId={review.review_run_id} version={review.version} onClose={() => setAsking(false)} /> : null}
    </Card>
  )
}

function SignoffDialog({ runId, version, onClose }: { runId: number; version: string; onClose: () => void }) {
  const client = useQueryClient()
  const [requestId] = useState(newRequestId)
  const [error, setError] = useState<string | null>(null)
  const [outdated, setOutdated] = useState(false)
  const sign = useMutation({
    mutationFn: () => api<Signoff>('/admin/migration/review/sign-off', { json: { run_id: runId, review_version: version }, idempotencyKey: requestId }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: migrationKeys.review })
      onClose()
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409 && err.code === 'stale_record') setOutdated(true)
      else {
        setError(err instanceof ApiError ? err.message : String(err))
        void client.invalidateQueries({ queryKey: migrationKeys.review })
      }
    },
  })
  const reload = () => {
    void client.invalidateQueries({ queryKey: migrationKeys.review })
    onClose()
  }
  return (
    <Dialog
      title="Sign off the master review"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          {outdated ? (
            <Button variant="primary" onClick={reload}>
              Reload the review
            </Button>
          ) : (
            <Button variant="primary" busy={sign.isPending} onClick={() => sign.mutate()}>
              Sign off
            </Button>
          )}
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {error ? <Note tone="error">{error}</Note> : null}
        {outdated ? (
          <Note tone="warn">
            The review has changed since you opened it, so nothing was signed. Reload the review, check what changed and sign it off again.
          </Note>
        ) : null}
        <p className="m-0">
          You confirm that the masters, the added fields, the value maps and the seeded lists of run {runId} are checked. The sign-off records who you are and when. A later run
          that changes a master, or a change to a value map, clears it.
        </p>
      </div>
    </Dialog>
  )
}

// --- Last run -------------------------------------------------------------------------------------

function LastRunCard({ run }: { run: RunSummary }) {
  const status = STATUS[run.status]
  const tables = run.tables ?? []
  return (
    <Card aria-labelledby="last-run-title">
      <CardHead id="last-run-title" title="Last run" actions={<Badge tone={status.tone}>{status.label}</Badge>} />
      <CardBody className="flex flex-wrap gap-x-8 gap-y-2">
        <SubText narrow text={KIND_TEXT[run.kind]} sub="Kind" />
        <SubText narrow text={run.started_at ? formatDateTime(run.started_at) : '—'} sub="Started" />
        <SubText narrow text={run.finished_at ? formatDateTime(run.finished_at) : '—'} sub="Finished" />
        <SubText narrow text={run.operator ?? '—'} sub="Run by" />
        <SubText narrow text={run.issues} sub="Issues listed" />
      </CardBody>
      {run.stop_reason ? (
        <CardBody>
          <Note tone="error">{run.stop_reason}</Note>
        </CardBody>
      ) : null}
      {tables.length === 0 ? (
        <EmptyState title="No table counts">
          {run.status === 'stopped' || run.status === 'failed' ? 'The run did not finish, so nothing it read was kept.' : 'This run read no table.'}
        </EmptyState>
      ) : (
        <DataTable
          label="Counts per source table"
          rows={tables}
          rowKey={(t) => t.table}
          columns={[
            { key: 'table', header: 'Source table', cell: (t) => t.table },
            { key: 'read', header: 'Read', align: 'right', cell: (t) => t.read },
            { key: 'added', header: 'Added', align: 'right', cell: (t) => t.added },
            { key: 'updated', header: 'Updated', align: 'right', cell: (t) => t.updated },
            { key: 'unchanged', header: 'Unchanged', align: 'right', cell: (t) => t.unchanged },
            { key: 'archived', header: 'Archived', align: 'right', cell: (t) => t.archived },
            { key: 'issues', header: 'Issues', align: 'right', cell: (t) => t.issues },
          ]}
        />
      )}
    </Card>
  )
}

// --- Masters, added fields, inactive values -------------------------------------------------------------

function MastersCard({ review }: { review: Review }) {
  const { can } = useAuth()
  return (
    <Card aria-labelledby="masters-title">
      <CardHead id="masters-title" title="Masters loaded" />
      {review.masters.length === 0 ? (
        <EmptyState title="No master was loaded">The last run loaded no master values.</EmptyState>
      ) : (
        <DataTable
          label="Masters loaded"
          rows={review.masters}
          rowKey={(m) => m.key}
          columns={[
            { key: 'master', header: 'Master', cell: (m) => <NameCell name={m.title} /> },
            { key: 'loaded', header: 'Loaded', align: 'right', cell: (m) => m.loaded },
            { key: 'active', header: 'Active', align: 'right', cell: (m) => m.active },
            { key: 'inactive', header: 'Loaded inactive', align: 'right', cell: (m) => m.inactive },
            {
              key: 'attention',
              header: 'Needs attention',
              align: 'right',
              cell: (m) => (m.needs_attention > 0 ? <Badge tone="amber">{m.needs_attention}</Badge> : <Badge tone="green">None</Badge>),
            },
            {
              key: 'open',
              header: 'Open',
              hideHeader: true,
              align: 'right',
              cell: (m) =>
                m.admin_key && can('masters.view') ? (
                  <Link to={`/admin/masters?m=${m.admin_key}`} aria-label={`Open ${m.title} in Masters and pricing`}>
                    Open in Masters
                  </Link>
                ) : null,
            },
          ]}
        />
      )}
    </Card>
  )
}

function FieldsCard({ review }: { review: Review }) {
  const { can } = useAuth()
  const fields = review.masters.flatMap((m) => m.added_fields.map((f) => ({ ...f, master: m })))
  const titles = new Map(review.masters.map((m) => [m.key, m]))
  return (
    <Card aria-labelledby="fields-title">
      <CardHead id="fields-title" title="Fields to fill" />
      <CardBody className="flex flex-col gap-3">
        <Hint>
          These fields do not exist in the current application. Fill them in Masters and pricing before go-live; the proposal comes from the value map. A
          category chosen on the treatment categories value map counts as filled, and the next run sets it on the treatment.
        </Hint>
        {fields.length === 0 ? (
          <EmptyState title="No added fields to fill">The loaded masters need no added field.</EmptyState>
        ) : (
          <DataTable
            label="Added fields"
            rows={fields}
            rowKey={(f) => `${f.master.key}:${f.field}`}
            columns={[
              { key: 'master', header: 'Master', cell: (f) => f.master.title },
              { key: 'field', header: 'Field', cell: (f) => f.label },
              { key: 'need', header: 'Needed', cell: (f) => (f.required ? 'Before sign-off' : 'To confirm') },
              {
                key: 'missing',
                header: 'Still to fill',
                align: 'right',
                cell: (f) => (f.missing > 0 ? <Badge tone="amber">{f.missing}</Badge> : <Badge tone="green">None</Badge>),
              },
            ]}
          />
        )}
      </CardBody>
      {review.truncated.to_fill ? (
        <CardBody>
          <Note tone="info">
            Showing the first {review.to_fill.length} of {review.to_fill_total} records with a field to fill.
          </Note>
        </CardBody>
      ) : null}
      {review.to_fill.length > 0 ? (
        <DataTable
          label="Records with a field to fill"
          rows={review.to_fill}
          rowKey={(t) => `${t.master}:${t.field}:${t.record_id}`}
          columns={[
            { key: 'record', header: 'Record', cell: (t) => <NameCell name={t.name} sub={titles.get(t.master)?.title} /> },
            { key: 'field', header: 'Field', cell: (t) => t.label },
            { key: 'proposed', header: 'Proposed', cell: (t) => t.proposed ?? 'No proposal' },
            {
              key: 'open',
              header: 'Open',
              hideHeader: true,
              align: 'right',
              cell: (t) =>
                can('masters.view') ? (
                  <Link to={`/admin/masters?m=${titles.get(t.master)?.admin_key ?? t.master}`} aria-label={`Open ${t.name} in Masters and pricing`}>
                    Open in Masters
                  </Link>
                ) : null,
            },
          ]}
        />
      ) : null}
    </Card>
  )
}

function InactiveCard({ review }: { review: Review }) {
  const [master, setMaster] = useState('')
  const masters = [...new Map(review.inactive.map((i) => [i.master, i.master_title])).entries()]
  const rows = review.inactive.filter((i) => master === '' || i.master === master)
  return (
    <Card aria-labelledby="inactive-title">
      <CardHead
        id="inactive-title"
        title="Loaded inactive"
        actions={
          masters.length > 1 ? (
            <Select
              label="Show master"
              hideLabel
              value={master}
              onChange={(e) => setMaster(e.target.value)}
              options={[{ value: '', label: 'All masters' }, ...masters.map(([key, title]) => ({ value: key, label: title }))]}
            />
          ) : undefined
        }
      />
      {review.truncated.inactive ? (
        <CardBody>
          <Note tone="info">
            Showing the first {review.inactive.length} of {review.inactive_total} values loaded inactive.
          </Note>
        </CardBody>
      ) : null}
      {review.inactive.length === 0 ? (
        <EmptyState title="Nothing was loaded inactive">Every value of the last run is active.</EmptyState>
      ) : (
        <DataTable
          label="Values loaded inactive"
          rows={rows}
          rowKey={(i) => `${i.master}:${i.record_id}`}
          columns={[
            { key: 'master', header: 'Master', cell: (i) => i.master_title },
            { key: 'value', header: 'Value', cell: (i) => <NameCell name={i.name} /> },
            { key: 'key', header: 'Legacy key', cell: (i) => <SubText narrow text={i.legacy_key ?? '—'} sub={i.legacy_table} /> },
            {
              key: 'why',
              header: 'Why',
              cell: (i) => (
                <div className="flex flex-col gap-1">
                  {i.reasons.map((r) => (
                    <span key={`${r.rule}:${r.field ?? ''}`}>{ruleText(r.rule, r.field)}</span>
                  ))}
                </div>
              ),
            },
          ]}
        />
      )}
    </Card>
  )
}

// --- Value maps and seeded lists -------------------------------------------------------------------

function ValueMapsCard({ review, canChange }: { review: Review; canChange: boolean }) {
  const [params] = useSearchParams()
  const kinds = review.value_maps
  const current = kinds.find((k) => k.kind === params.get('kind')) ?? kinds[0]
  return (
    <Card aria-labelledby="maps-title">
      <CardHead id="maps-title" title="Value maps" />
      {!current ? (
        <EmptyState title="No value maps">The current application keeps no list as free text.</EmptyState>
      ) : (
        <>
          <CardBody className="flex flex-col gap-3">
            <Hint>
              The current application keeps these lists as free text inside its records. Each old value becomes a value of the new list; check what is proposed and change it where needed.
            </Hint>
            <Tabs
              label="Value map kinds"
              current={current.kind}
              items={kinds.map((k) => ({
                key: k.kind,
                label: k.without_target > 0 ? `${k.title} (${k.without_target} open)` : k.title,
                to: `/admin/migration/review?kind=${k.kind}`,
              }))}
            />
          </CardBody>
          <ValueMapTable key={current.kind} kind={current.kind} canChange={canChange} />
        </>
      )}
    </Card>
  )
}

function SeededCard({ review }: { review: Review }) {
  return (
    <Card aria-labelledby="seeded-title">
      <CardHead id="seeded-title" title="Seeded lists" />
      <CardBody className="flex flex-col gap-3">
        <Hint>These lists do not exist in the current application. They start with the values below; change them in Masters and pricing.</Hint>
        {review.seeded.length === 0 ? (
          <EmptyState title="No list was seeded">Every list came from the current application.</EmptyState>
        ) : (
          <DataTable
            label="Seeded lists"
            rows={review.seeded}
            rowKey={(s) => s.master}
            columns={[
              { key: 'list', header: 'List', cell: (s) => <NameCell name={s.title} sub={`${s.values.length} values`} /> },
              {
                key: 'values',
                header: 'Values',
                cell: (s) => (
                  <div className="flex flex-wrap gap-1.5">
                    {s.values.map((v) => (
                      <Badge key={v.id} tone={v.is_active ? 'teal' : 'grey'}>
                        {v.name}
                      </Badge>
                    ))}
                  </div>
                ),
              },
            ]}
          />
        )}
      </CardBody>
    </Card>
  )
}
