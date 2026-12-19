import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { VersionList } from '../../components/ui/VersionList'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { Builder } from './Builder'
import { errorText, keys, PERMISSION, useChecklist, usePastVersion, type Detail } from './checklistsApi'
import { ReadOnlyVersion } from './ReadOnlyVersion'

/** The template page (PRD #70 req. 1, 2, 14): the version history beside the current version, which an administrator
 *  edits in the builder (checklists.manage) and everyone else reads. An earlier version is read-only. */
export function ChecklistPage() {
  const id = Number(useParams().templateId)
  const { can } = useAuth()
  const client = useQueryClient()
  const detail = useChecklist(id)
  const [chosen, setChosen] = useState<number | null>(null)
  const [saved, setSaved] = useState<string | null>(null)
  const [reloads, setReloads] = useState(0)
  if (detail.isPending) return <LoadingState label="Loading the checklist…" />
  if (detail.isError) return <ErrorState message={errorText(detail.error)} onRetry={() => void detail.refetch()} />
  const d: Detail = detail.data
  const selected = chosen ?? d.current.number
  const names = new Map(d.current.questions.map((q) => [q.question_key, q.text]))
  const waiting = d.current.not_ready.map((key) => names.get(key) ?? 'A question')
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title={d.template.name}
        description={`${d.template.use_label} · Version ${d.current.number}`}
        actions={<Link to="/admin/settings/checklists">All checklists</Link>}
      />
      {waiting.length > 0 ? (
        <Note>{`These choice questions have no options, so the checklist cannot be filled until they have: ${waiting.join(', ')}.`}</Note>
      ) : null}
      {saved ? <Note tone="ok">{saved}</Note> : null}
      <div className="grid items-start gap-[18px] lg:grid-cols-[minmax(0,1fr)_300px]">
        {selected !== d.current.number ? (
          <PastVersion id={d.template.id} number={selected} />
        ) : can(PERMISSION.manage) ? (
          <Builder
            key={`${d.current.id}:${d.current.version}:${reloads}`}
            templateId={d.template.id}
            current={d.current}
            onSaved={(message) => setSaved(message)}
            onReload={async () => {
              await client.invalidateQueries({ queryKey: keys.all })
              setSaved(null)
              setReloads((n) => n + 1)
            }}
          />
        ) : (
          <ReadOnlyVersion version={d.current} />
        )}
        <Card aria-label="Version history">
          <CardHead title="Versions" />
          <CardBody className="flex flex-col gap-2">
            <VersionList
              label="Versions"
              selected={selected}
              onSelect={(key) => {
                setChosen(Number(key))
                setSaved(null)
              }}
              items={d.versions.map((v, i) => ({
                key: v.number,
                title: `Version ${v.number}`,
                badge: [i === 0 ? 'Current' : null, v.used ? 'In use' : null].filter(Boolean).join(' · ') || undefined,
                sub: `Created ${formatDate(v.created_at)}${v.created_by_name ? ` by ${v.created_by_name}` : ''}`,
              }))}
            />
            <Hint>A version that has been used for an assessment is never changed. Saving it makes the next version.</Hint>
          </CardBody>
        </Card>
      </div>
    </div>
  )
}

function PastVersion({ id, number }: { id: number; number: number }) {
  const version = usePastVersion(id, number, true)
  if (version.isPending) return <LoadingState label="Loading the version…" />
  if (version.isError) return <ErrorState message={errorText(version.error)} onRetry={() => void version.refetch()} />
  return <ReadOnlyVersion version={version.data.version} />
}
