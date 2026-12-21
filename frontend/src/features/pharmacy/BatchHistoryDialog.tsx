import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { DataTable } from '../../components/ui/DataTable'
import { Dialog } from '../../components/ui/Dialog'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { formatDateTime } from '../../lib/format'
import { formatQuantity, MOVEMENT_LABEL, signedQuantity, useBatchDetail, type Movement } from './pharmacyApi'

/** The movements of one batch, newest first: every change of its count has a row with who and when. */
export function BatchHistoryDialog({ batchId, title, onClose }: { batchId: number; title: string; onClose: () => void }) {
  const [page, setPage] = useState(1)
  const detail = useBatchDetail(batchId, page)
  return (
    <Dialog title={title} onClose={onClose} wide footer={<Button onClick={onClose}>Close</Button>}>
      {detail.isPending ? (
        <LoadingState label="Loading the movements…" />
      ) : detail.isError ? (
        <ErrorState title="The movements could not be loaded" message={detail.error.message} onRetry={() => void detail.refetch()} />
      ) : detail.data.items.length === 0 ? (
        <EmptyState title="No movements yet" icon="box" />
      ) : (
        <>
          <DataTable
            label="Movements"
            rows={detail.data.items}
            rowKey={(m) => m.id}
            columns={[
              { key: 'when', header: 'When', cell: (m: Movement) => formatDateTime(m.moved_at) },
              { key: 'kind', header: 'Type', cell: (m: Movement) => MOVEMENT_LABEL[m.kind] ?? m.kind },
              { key: 'change', header: 'Change', align: 'right', cell: (m: Movement) => signedQuantity(m.quantity) },
              { key: 'after', header: 'On hand after', align: 'right', cell: (m: Movement) => formatQuantity(m.quantity_after) },
              { key: 'by', header: 'By', cell: (m: Movement) => m.created_by ?? '—' },
            ]}
          />
          {detail.data.total > detail.data.page_size ? (
            <Pager page={page} pageSize={detail.data.page_size} total={detail.data.total} onPage={setPage} unit={['movement', 'movements']} />
          ) : null}
        </>
      )}
    </Dialog>
  )
}
