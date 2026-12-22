import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Badge, Hint, Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { useRequestId } from '../reception/idempotency'
import { errorText, keys, PERMISSION, useChecklists, type Template, type TemplateRow, type VersionRow } from './checklistsApi'

const USE = 'reception_intake'

/** Settings › Checklists (PRD #70 req. 1, 2, 14; REQ-ASM-003, D-27): the checklist templates with their use, current
 *  version and how many choice questions still need options. The page opens read-only for a user without
 *  checklists.manage (the manager, who reads Settings). */
export function ChecklistsPage() {
  const { can } = useAuth()
  const list = useChecklists()
  const [creating, setCreating] = useState(false)
  const manage = can(PERMISSION.manage)
  const add = manage ? (
    <Button variant="primary" onClick={() => setCreating(true)}>
      New checklist
    </Button>
  ) : null
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader title="Checklists" description="The questions reception asks, kept in versions. Answers keep the version they were given against." actions={add} />
      <Card>
        {list.isPending ? (
          <LoadingState label="Loading the checklists…" />
        ) : list.isError ? (
          <ErrorState title="The checklists could not be loaded" message={list.error.message} onRetry={() => void list.refetch()} />
        ) : list.data.items.length === 0 ? (
          <EmptyState title="No checklists yet" icon="list" action={add}>
            {manage ? 'Create the reception intake checklist, then add its questions.' : 'An administrator creates the checklist.'}
          </EmptyState>
        ) : (
          <DataTable
            label="Checklists"
            rows={list.data.items}
            rowKey={(t) => t.id}
            columns={[
              { key: 'name', header: 'Checklist', cell: (t) => <Link to={`/admin/settings/checklists/${t.id}`}>{t.name}</Link> },
              { key: 'use', header: 'Use', cell: (t) => t.use_label },
              { key: 'version', header: 'Current version', cell: (t) => (t.current_number === null ? '—' : `Version ${t.current_number}`) },
              { key: 'questions', header: 'Questions', cell: (t) => `${t.questions} ${t.questions === 1 ? 'question' : 'questions'}` },
              { key: 'status', header: 'Status', cell: (t) => <Status row={t} /> },
            ]}
          />
        )}
      </Card>
      {creating ? <NewChecklistDialog onClose={() => setCreating(false)} /> : null}
    </div>
  )
}

function Status({ row }: { row: TemplateRow }) {
  return row.not_ready > 0 ? (
    <Badge tone="amber">{`${row.not_ready} ${row.not_ready === 1 ? 'question needs' : 'questions need'} options`}</Badge>
  ) : (
    <Badge tone="green">Ready to fill</Badge>
  )
}

function NewChecklistDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const requestId = useRequestId()
  const [name, setName] = useState('')
  const [error, setError] = useState<{ message: string; field: string | null } | null>(null)
  const create = useMutation({
    mutationFn: (body: { name: string; use: string }) => api<{ template: Template; current: VersionRow }>('/checklists', { json: body, idempotencyKey: requestId.idFor(body) }),
    onSuccess: async (made) => {
      requestId.forget()
      await client.invalidateQueries({ queryKey: keys.all })
      navigate(`/admin/settings/checklists/${made.template.id}`)
    },
    onError: (err) => setError({ message: errorText(err), field: err instanceof ApiError ? err.field : null }),
  })
  return (
    <SidePanel
      title="New checklist"
      onClose={onClose}
      footer={
        <>
          <PanelCancel>Cancel</PanelCancel>
          <Button variant="primary" busy={create.isPending} onClick={() => create.mutate({ name: name.trim(), use: USE })}>
            Create checklist
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <TextField label="Name" required value={name} error={error?.field === 'name' ? error.message : undefined} onChange={(e) => setName(e.target.value)} />
        <Hint>Use: Reception intake. The consultation checklist comes with the consultation screen.</Hint>
        {error && error.field !== 'name' ? <Note tone="error">{error.message}</Note> : null}
      </div>
    </SidePanel>
  )
}
