import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { DataTable, NameCell, RowActions } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { MoneyText } from '../../components/ui/MoneyText'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { useDebounced } from '../reception/receptionApi'
import { AdjustDialog } from './AdjustDialog'
import { BatchHistoryDialog } from './BatchHistoryDialog'
import { formatQuantity, isZero, PERMISSION, useStock, type Batch, type StockItem } from './pharmacyApi'

// Pharmacy › Stock › Stock (PRD #86 req. 1, 3, 4): each item with what is available (not expired), its batches with their expiry
// marks, and Adjust and History per batch. An expired batch is marked and never sold.

const KINDS = [
  { value: 'all', label: 'All items' },
  { value: 'medicine', label: 'Medicines' },
  { value: 'consumable', label: 'Consumables' },
  { value: 'retail', label: 'Retail items' },
]
const STATUS = { ok: ['OK', 'green'], low: ['Low', 'rose'], out: ['Out of stock', 'grey'] } as const

type Open = { kind: 'adjust' | 'history'; item: StockItem; batch: Batch } | null

export function StockTab() {
  const { can } = useAuth()
  const [kind, setKind] = useState('all')
  const [text, setText] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<Open>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const q = useDebounced(text.trim())
  const stock = useStock({ q, kind, page })
  const change = (apply: () => void) => {
    apply()
    setPage(1)
  }
  return (
    <>
      {flash ? <Note tone="ok">{flash}</Note> : null}
      <Card>
        <FilterBar
          searchLabel="Search item or code"
          search={text}
          onSearch={(v) => change(() => setText(v))}
          chips={KINDS}
          filter={kind}
          onFilter={(v) => change(() => setKind(v))}
          shown={stock.data?.items.length ?? 0}
          unit={['item', 'items']}
        />
        {stock.isPending ? (
          <LoadingState label="Loading the stock…" />
        ) : stock.isError ? (
          <ErrorState title="The stock could not be loaded" message={stock.error.message} onRetry={() => void stock.refetch()} />
        ) : stock.data.items.length === 0 ? (
          <EmptyState title="No stock here" icon="box">
            Nothing matches this search. Stock comes in with a supplier invoice.
          </EmptyState>
        ) : (
          <>
            <DataTable
              label="Stock by item"
              rows={stock.data.items}
              rowKey={(i) => i.medicine_id}
              columns={[
                {
                  key: 'item',
                  header: 'Item',
                  cell: (i: StockItem) => (
                    <NameCell
                      name={i.name}
                      sub={[i.item_code, i.category, i.gst_pct ? `GST ${formatQuantity(i.gst_pct)}%` : null, i.shelf ? `shelf ${i.shelf}` : null].filter(Boolean).join(' · ')}
                    />
                  ),
                },
                {
                  key: 'batches',
                  header: 'Batches',
                  cell: (i: StockItem) =>
                    i.batches.length === 0 ? (
                      <Hint>No batch holds stock.</Hint>
                    ) : (
                      <DataTable
                        label={`Batches of ${i.name}`}
                        rows={i.batches}
                        rowKey={(b) => b.id}
                        columns={[
                          { key: 'batch', header: 'Batch', cell: (b: Batch) => <span className="whitespace-nowrap">{b.batch_number}</span> },
                          { key: 'expiry', header: 'Expiry', cell: (b: Batch) => <span className="whitespace-nowrap">{formatDate(b.expiry)}</span> },
                          { key: 'quantity', header: 'Qty', align: 'right', cell: (b: Batch) => formatQuantity(b.quantity) },
                          { key: 'rate', header: 'Rate', align: 'right', cell: (b: Batch) => <MoneyText value={b.purchase_rate} /> },
                          { key: 'mrp', header: 'MRP', align: 'right', cell: (b: Batch) => <MoneyText value={b.mrp} /> },
                          {
                            key: 'status',
                            header: 'Expiry status',
                            cell: (b: Batch) => (b.expired ? <Badge tone="rose">Expired</Badge> : b.near_expiry ? <Badge tone="amber">Near expiry</Badge> : null),
                          },
                          {
                            key: 'actions',
                            header: 'Actions',
                            hideHeader: true,
                            align: 'right',
                            cell: (b: Batch) => (
                              <RowActions>
                                <Button size="sm" aria-label={`History of batch ${b.batch_number}`} onClick={() => setOpen({ kind: 'history', item: i, batch: b })}>
                                  History
                                </Button>
                                {can(PERMISSION.adjust) ? (
                                  <Button size="sm" aria-label={`Adjust batch ${b.batch_number}`} onClick={() => setOpen({ kind: 'adjust', item: i, batch: b })}>
                                    Adjust
                                  </Button>
                                ) : null}
                              </RowActions>
                            ),
                          },
                        ]}
                      />
                    ),
                },
                { key: 'available', header: 'In stock', align: 'right', cell: (i: StockItem) => formatQuantity(i.available) },
                { key: 'reorder', header: 'Reorder at', align: 'right', cell: (i: StockItem) => (i.reorder_level ? formatQuantity(i.reorder_level) : '—') },
                {
                  key: 'status',
                  header: 'Status',
                  cell: (i: StockItem) => (
                    <div className="flex flex-wrap gap-1">
                      <Badge tone={STATUS[i.status][1]}>{STATUS[i.status][0]}</Badge>
                      {!isZero(i.expired) ? <Badge tone="amber">Expired stock</Badge> : null}
                      {i.kind === 'consumable' ? <Badge tone="grey">Not for sale</Badge> : null}
                    </div>
                  ),
                },
              ]}
            />
            {stock.data.total > stock.data.page_size ? (
              <Pager page={page} pageSize={stock.data.page_size} total={stock.data.total} onPage={setPage} unit={['item', 'items']} />
            ) : null}
          </>
        )}
      </Card>
      {open?.kind === 'adjust' ? (
        <AdjustDialog
          itemName={open.item.name}
          batch={open.batch}
          onClose={() => setOpen(null)}
          onDone={(message) => {
            setOpen(null)
            setFlash(message)
          }}
        />
      ) : null}
      {open?.kind === 'history' ? <BatchHistoryDialog batchId={open.batch.id} title={`${open.item.name} · batch ${open.batch.batch_number}`} onClose={() => setOpen(null)} /> : null}
    </>
  )
}
