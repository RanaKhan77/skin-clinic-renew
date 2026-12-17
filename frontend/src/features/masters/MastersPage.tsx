import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { SideList, type SideListGroup } from '../../components/ui/SideList'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { ImportDialog } from './ImportDialog'
import { RichList } from './MasterList'
import { DEFAULT_MASTER, nounOf, useCatalogue, type MasterMeta } from './mastersApi'
import { SimpleListTable } from './SimpleListTable'

// Admin › Masters and pricing (F-04-T5, Master PRD F-04-T07; PRD #25 req. 10; prototype "Masters &
// pricing"). One entry per master the user may see (the catalogue answers only those), a list with
// search and status filter, inline add for simple lists and an edit form for rich masters,
// deactivate and reactivate, "Used in" and Import. Values are never deleted (inv#5). The server
// checks every action (inv#3); the screen hides what the catalogue says the user may not do.

export function MastersPage() {
  const catalogue = useCatalogue()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const list = catalogue.data ?? []
  const asked = params.get('m')
  const current = list.find((m) => m.key === asked) ?? list.find((m) => m.key === DEFAULT_MASTER) ?? list[0]

  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader title="Masters and pricing" description="Every list the screens use. Add, rename, deactivate or import, without a release." />
      {catalogue.isPending ? (
        <Card>
          <LoadingState label="Loading masters…" />
        </Card>
      ) : catalogue.isError ? (
        <Card>
          <ErrorState message={catalogue.error.message} onRetry={() => void catalogue.refetch()} />
        </Card>
      ) : !current ? (
        <Card>
          <EmptyState title="No masters to show" />
        </Card>
      ) : (
        <>
          <Select
            label="Master list"
            className="max-w-[420px] xl:hidden"
            value={current.key}
            onChange={(e) => void navigate(`/admin/masters?m=${e.target.value}`)}
            options={list.map((m) => ({ value: m.key, label: `${m.title} (${m.counts.active})` }))}
          />
          <div className="grid items-start gap-[18px] xl:grid-cols-[260px_minmax(0,1fr)]">
            <Card className="hidden xl:block">
              <CardBody className="px-2.5 py-3">
                <SideList label="Masters" groups={groupsOf(list)} current={current.key} />
              </CardBody>
            </Card>
            <MasterCard key={current.key} meta={current} />
          </div>
        </>
      )}
    </div>
  )
}

function groupsOf(list: MasterMeta[]): SideListGroup[] {
  const groups: SideListGroup[] = []
  for (const m of list) {
    let group = groups.find((g) => g.title === m.group)
    if (!group) groups.push((group = { title: m.group, items: [] }))
    group.items.push({ key: m.key, label: m.title, count: m.counts.active, to: `/admin/masters?m=${m.key}` })
  }
  return groups
}

/** The chosen master: its heading with Import and Add, and its list. */
function MasterCard({ meta }: { meta: MasterMeta }) {
  const [importing, setImporting] = useState(false)
  const [adding, setAdding] = useState(false)
  const canImport = meta.may_manage && meta.import_enabled
  return (
    <Card aria-labelledby={`master-${meta.key}`}>
      <CardHead
        id={`master-${meta.key}`}
        title={meta.title}
        actions={
          <>
            {canImport ? (
              <Button size="sm" icon="upload" onClick={() => setImporting(true)}>
                Import
              </Button>
            ) : null}
            {meta.kind === 'rich' && meta.may_manage ? (
              <Button size="sm" variant="primary" icon="plus" onClick={() => setAdding(true)}>
                Add {nounOf(meta.key)}
              </Button>
            ) : null}
          </>
        }
      />
      {meta.kind === 'simple' ? <SimpleListTable meta={meta} /> : <RichList meta={meta} adding={adding} onAdded={() => setAdding(false)} />}
      {importing ? <ImportDialog meta={meta} onClose={() => setImporting(false)} /> : null}
    </Card>
  )
}
