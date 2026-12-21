import { useState } from 'react'
import { Link } from 'react-router'
import { Card, CardBody } from '../../components/ui/Card'
import { DataTable, NameCell } from '../../components/ui/DataTable'
import { MoneyText } from '../../components/ui/MoneyText'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { useAuth } from '../../lib/authContext'
import { formatDate, formatDateTime } from '../../lib/format'
import { useDebounced } from '../reception/receptionApi'
import {
  formatQuantity, query, signedQuantity, useList, usePharmacyOptions,
  type AdjustmentList, type AdjustmentRow, type DeadList, type ExpiryList, type ReorderList,
} from './pharmacyApi'

// Pharmacy › Stock › Expiry, Reorder, Dead stock and Adjustments (PRD #86 req. 3, 8; BR-PHA-039, BR-PHA-042): lists computed on
// read by the server. An expired batch stays on the expiry list while it holds stock, until an adjustment or a return clears it.

type Failure = { error: Error }
const ListError = ({ title, error, retry }: { title: string; error: Failure['error']; retry: () => void }) => <ErrorState title={title} message={error.message} onRetry={retry} />

export function ExpiryTab() {
  const options = usePharmacyOptions()
  const [days, setDays] = useState<string | null>(null)
  const chosen = useDebounced(days)
  const valid = chosen !== null && /^[1-9]\d{0,3}$/.test(chosen) ? chosen : null
  const list = useList<ExpiryList>('expiry', `/pharmacy/stock/expiry${query({ days: valid })}`)
  const shown = days ?? String(list.data?.days ?? options.data?.expiry_alert_days ?? '')
  return (
    <Card>
      <CardBody className="grid gap-3 md:grid-cols-3">
        <TextField
          label="Days ahead"
          type="number"
          min={1}
          max={3650}
          value={shown}
          hint="Batches that expire within this many days. Changing it here only changes this view; the clinic's setting is in Settings."
          onChange={(e) => setDays(e.target.value)}
        />
      </CardBody>
      {list.isPending ? (
        <LoadingState label="Loading the expiry list…" />
      ) : list.isError ? (
        <ListError title="The expiry list could not be loaded" error={list.error} retry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <EmptyState title="Nothing is expired or near expiry" icon="clock">
          No batch with stock expires within {list.data.days} days.
        </EmptyState>
      ) : (
        <DataTable
          label="Expiry list"
          rows={list.data.items}
          rowKey={(b) => b.batch_id}
          columns={[
            { key: 'item', header: 'Item', cell: (b) => <NameCell name={b.item_name} sub={b.item_code} /> },
            { key: 'batch', header: 'Batch', cell: (b) => b.batch_number },
            { key: 'expiry', header: 'Expiry', cell: (b) => formatDate(b.expiry) },
            { key: 'left', header: 'Time left', cell: (b) => (b.days_left < 0 ? `${-b.days_left} days ago` : `${b.days_left} days`) },
            { key: 'quantity', header: 'Quantity', align: 'right', cell: (b) => formatQuantity(b.quantity) },
            { key: 'value', header: 'Value', align: 'right', cell: (b) => <MoneyText value={b.value} /> },
            { key: 'status', header: 'Status', cell: (b) => (b.status === 'expired' ? <Badge tone="rose">Expired</Badge> : <Badge tone="amber">Near expiry</Badge>) },
          ]}
        />
      )}
    </Card>
  )
}

export function ReorderTab() {
  const { can } = useAuth()
  const list = useList<ReorderList>('reorder', '/pharmacy/stock/reorder')
  return (
    <Card>
      {list.isPending ? (
        <LoadingState label="Loading the reorder list…" />
      ) : list.isError ? (
        <ListError title="The reorder list could not be loaded" error={list.error} retry={() => void list.refetch()} />
      ) : (
        <>
          {list.data.without_level > 0 ? (
            <CardBody>
              <Note tone="info">
                {list.data.without_level} active {list.data.without_level === 1 ? 'item has' : 'items have'} no reorder level, so {list.data.without_level === 1 ? 'it is' : 'they are'} not listed.{' '}
                {can('masters.view') || can('masters.pharmacy.manage') ? <Link to="/admin/masters">Set the levels in Masters</Link> : 'The clinic sets the levels in Masters.'}
              </Note>
            </CardBody>
          ) : null}
          {list.data.items.length === 0 ? (
            <EmptyState title="Nothing to reorder" icon="check">
              Every item with a reorder level has more than that available.
            </EmptyState>
          ) : (
            <DataTable
              label="Reorder list"
              rows={list.data.items}
              rowKey={(i) => i.medicine_id}
              columns={[
                { key: 'item', header: 'Item', cell: (i) => <NameCell name={i.name} sub={i.item_code} /> },
                { key: 'available', header: 'Available', align: 'right', cell: (i) => formatQuantity(i.available) },
                { key: 'level', header: 'Reorder at', align: 'right', cell: (i) => formatQuantity(i.reorder_level) },
              ]}
            />
          )}
        </>
      )}
    </Card>
  )
}

export function DeadTab() {
  const list = useList<DeadList>('dead', '/pharmacy/stock/dead')
  return (
    <Card>
      {list.isPending ? (
        <LoadingState label="Loading the dead-stock list…" />
      ) : list.isError ? (
        <ListError title="The dead-stock list could not be loaded" error={list.error} retry={() => void list.refetch()} />
      ) : (
        <>
          <CardBody>
            <Hint>
              No outward movement for {list.data.days} days. Value of this stock: <MoneyText value={list.data.value_total} />
            </Hint>
          </CardBody>
          {list.data.items.length === 0 ? (
            <EmptyState title="No dead stock" icon="check">
              Every item with stock moved out within {list.data.days} days.
            </EmptyState>
          ) : (
            <DataTable
              label="Dead stock"
              rows={list.data.items}
              rowKey={(b) => b.batch_id}
              columns={[
                { key: 'item', header: 'Item', cell: (b) => <NameCell name={b.item_name} sub={b.item_code} /> },
                { key: 'batch', header: 'Batch', cell: (b) => b.batch_number },
                { key: 'quantity', header: 'Quantity', align: 'right', cell: (b) => formatQuantity(b.quantity) },
                { key: 'value', header: 'Value', align: 'right', cell: (b) => <MoneyText value={b.value} /> },
                { key: 'last', header: 'Last outward', cell: (b) => (b.last_outward ? formatDate(b.last_outward) : <Hint>Never</Hint>) },
              ]}
            />
          )}
        </>
      )}
    </Card>
  )
}

export function AdjustmentsTab() {
  const [page, setPage] = useState(1)
  const list = useList<AdjustmentList>('adjustments', `/pharmacy/adjustments${query({ page })}`)
  return (
    <Card>
      {list.isPending ? (
        <LoadingState label="Loading the adjustments…" />
      ) : list.isError ? (
        <ListError title="The adjustments could not be loaded" error={list.error} retry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <EmptyState title="No adjustments yet" icon="list">
          Adjustments made to a batch, with their reason, are listed here.
        </EmptyState>
      ) : (
        <>
          <DataTable
            label="Adjustments"
            rows={list.data.items}
            rowKey={(a) => a.id}
            columns={[
              { key: 'when', header: 'When', cell: (a: AdjustmentRow) => formatDateTime(a.created_at) },
              { key: 'item', header: 'Item', cell: (a: AdjustmentRow) => <NameCell name={a.item_name} sub={`batch ${a.batch_number}`} /> },
              { key: 'change', header: 'Change', align: 'right', cell: (a: AdjustmentRow) => signedQuantity(a.quantity) },
              { key: 'after', header: 'On hand after', align: 'right', cell: (a: AdjustmentRow) => formatQuantity(a.quantity_after) },
              { key: 'reason', header: 'Reason', cell: (a: AdjustmentRow) => a.reason },
              { key: 'note', header: 'Note', cell: (a: AdjustmentRow) => a.note ?? '—' },
              { key: 'by', header: 'By', cell: (a: AdjustmentRow) => a.created_by ?? '—' },
            ]}
          />
          {list.data.total > list.data.page_size ? <Pager page={page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} unit={['adjustment', 'adjustments']} /> : null}
        </>
      )}
    </Card>
  )
}
