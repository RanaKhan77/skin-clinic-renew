import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { Badge } from '../../components/ui/Misc'
import { Preview } from './Preview'
import { KIND_OPTIONS, type VersionRow } from './checklistsApi'

const kindLabel = (kind: string) => KIND_OPTIONS.find((k) => k.value === kind)?.label ?? kind

/** The questions of one version as a table: for a user who may not edit, and for an earlier version. */
export function QuestionsTable({ version }: { version: VersionRow }) {
  return (
    <DataTable
      label={`Questions of version ${version.number}`}
      rows={version.questions}
      rowKey={(q) => q.id}
      muted={(q) => !q.is_active}
      columns={[
        { key: 'n', header: 'No.', cell: (q) => version.questions.indexOf(q) + 1 },
        { key: 'text', header: 'Question', cell: (q) => (q.is_active ? q.text : `${q.text} (inactive)`) },
        { key: 'kind', header: 'Kind', cell: (q) => kindLabel(q.kind) },
        { key: 'required', header: 'Required', cell: (q) => (q.required ? <Badge tone="teal">Required</Badge> : '—') },
        { key: 'options', header: 'Options', cell: (q) => (q.options.length === 0 ? '—' : q.options.map((o) => (o.is_active ? o.label : `${o.label} (inactive)`)).join(', ')) },
      ]}
    />
  )
}

export function ReadOnlyVersion({ version }: { version: VersionRow }) {
  const [preview, setPreview] = useState(false)
  const questions = version.questions.map((q) => ({ key: q.id, text: q.text, kind: q.kind, required: q.required, is_active: q.is_active, options: q.options.map((o) => ({ key: o.id, label: o.label, is_active: o.is_active })) }))
  if (preview) {
    return (
      <div className="flex flex-col gap-3">
        <div>
          <Button onClick={() => setPreview(false)}>Back to the questions</Button>
        </div>
        <Preview questions={questions} />
      </div>
    )
  }
  return (
    <Card aria-label={`Version ${version.number}`}>
      <CardHead title={`Version ${version.number}`} actions={<Button size="sm" onClick={() => setPreview(true)}>Preview</Button>} />
      <QuestionsTable version={version} />
    </Card>
  )
}
