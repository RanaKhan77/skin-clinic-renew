import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { Detail, DetailList } from '../../components/ui/Detail'
import { MoneyText } from '../../components/ui/MoneyText'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TotalsPanel } from '../../components/ui/TotalsPanel'
import { useAuth } from '../../lib/authContext'
import { NotFoundPage } from '../home/NotFoundPage'
import { formatDate } from '../../lib/format'
import { CancelInvoiceDialog } from './CancelInvoiceDialog'
import { formatQuantity, isZero, PERMISSION, useInvoice, type InvoiceDetail, type InvoiceLine } from './pharmacyApi'
import { InvoiceStatusBadge } from './pharmacyParts'
import { ReturnDialog } from './ReturnDialog'

// Pharmacy › Purchases › one invoice (PRD #86 req. 2, 5, 6; tech spec §Supplier invoice): the lines with their GST, the totals, the
// returns and the payments applied, with Cancel invoice (a reason, while its stock is untouched) and Return to supplier.

export function PurchaseDetailPage() {
  const id = Number(useParams().invoiceId)
  const valid = Number.isInteger(id) && id > 0
  const detail = useInvoice(valid ? id : null)
  // An address that is not an invoice number never loads (the query is not run): say so instead of loading forever.
  if (!valid) return <NotFoundPage />
  if (detail.isPending) return <LoadingState label="Loading the invoice…" />
  if (detail.isError) return <ErrorState title="The invoice could not be loaded" message={detail.error.message} onRetry={() => void detail.refetch()} />
  return <InvoiceView detail={detail.data} />
}

type Open = { kind: 'cancel' } | { kind: 'return'; lineId: number } | null

function InvoiceView({ detail }: { detail: InvoiceDetail }) {
  const { can } = useAuth()
  const [open, setOpen] = useState<Open>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const inv = detail.invoice
  const saved = inv.status === 'saved'
  const t = inv.totals
  const inter = inv.gst_mode === 'inter'
  return (
    <>
      <PageHeader
        title={`Invoice ${inv.invoice_number}`}
        description={<Link to="/pharmacy/purchases">All purchases</Link>}
        actions={
          saved && can(PERMISSION.cancel) ? (
            <Button variant="danger" onClick={() => setOpen({ kind: 'cancel' })}>
              Cancel invoice
            </Button>
          ) : null
        }
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      {!saved ? <Note tone="warn">This invoice was cancelled. Reason: {inv.cancelled_reason ?? 'not recorded'}</Note> : null}
      <Card>
        <CardBody>
          <DetailList>
            <Detail label="Entry number">{inv.entry_number}</Detail>
            <Detail label="Supplier">
              <Link to={`/pharmacy/suppliers/${inv.supplier_id}`}>{inv.supplier_name}</Link>
            </Detail>
            <Detail label="Invoice date">{formatDate(inv.invoice_date)}</Detail>
            <Detail label="Delivery note">
              {[inv.delivery_number, inv.delivery_date ? formatDate(inv.delivery_date) : null].filter(Boolean).join(' · ')}
            </Detail>
            <Detail label="Due date">{inv.due_date ? formatDate(inv.due_date) : <Hint>No credit period</Hint>}</Detail>
            <Detail label="Status">
              <InvoiceStatusBadge status={inv.display_status ?? inv.status} />
            </Detail>
            <Detail label="Outstanding">{saved ? <MoneyText value={inv.outstanding} /> : null}</Detail>
            <Detail label="GST">{inter ? 'IGST (supplier in another state)' : 'CGST and SGST (supplier in the branch state)'}</Detail>
          </DetailList>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Lines" />
        <DataTable
          label="Invoice lines"
          rows={inv.lines}
          rowKey={(l) => l.id}
          columns={[
            { key: 'item', header: 'Item', cell: (l: InvoiceLine) => l.item_name },
            { key: 'batch', header: 'Batch', cell: (l: InvoiceLine) => l.batch_number },
            { key: 'expiry', header: 'Expiry', cell: (l: InvoiceLine) => formatDate(l.expiry) },
            {
              key: 'quantity',
              header: 'Qty',
              align: 'right',
              cell: (l: InvoiceLine) => (!isZero(l.free_quantity) ? `${formatQuantity(l.quantity)} + ${formatQuantity(l.free_quantity)} free` : formatQuantity(l.quantity)),
            },
            { key: 'rate', header: 'Rate', align: 'right', cell: (l: InvoiceLine) => <MoneyText value={l.rate} /> },
            { key: 'mrp', header: 'MRP', align: 'right', cell: (l: InvoiceLine) => <MoneyText value={l.mrp} /> },
            { key: 'discount', header: 'Disc %', align: 'right', cell: (l: InvoiceLine) => formatQuantity(l.discount_pct) },
            { key: 'gst', header: 'GST %', align: 'right', cell: (l: InvoiceLine) => formatQuantity(l.gst_pct) },
            { key: 'amount', header: 'Amount', align: 'right', cell: (l: InvoiceLine) => <MoneyText value={l.amount} /> },
            {
              key: 'actions',
              header: 'Actions',
              hideHeader: true,
              align: 'right',
              cell: (l: InvoiceLine) =>
                saved && can(PERMISSION.manage) ? (
                  <Button size="sm" aria-label={`Return ${l.item_name}, batch ${l.batch_number}`} onClick={() => setOpen({ kind: 'return', lineId: l.id })}>
                    Return
                  </Button>
                ) : null,
            },
          ]}
        />
        <CardBody className="flex justify-end">
          <TotalsPanel
            label="Invoice totals"
            lines={[
              { label: 'Gross', value: t.gross },
              { label: 'Discount', value: t.discount },
              { label: 'Taxable', value: t.taxable },
              ...(inter
                ? [{ label: 'IGST', value: t.igst }]
                : [
                    { label: 'CGST', value: t.cgst },
                    { label: 'SGST', value: t.sgst },
                  ]),
              { label: 'Round-off', value: t.round_off },
            ]}
            total={{ label: 'Total', value: t.grand_total }}
          />
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Returns to the supplier" />
        {detail.returns.length === 0 ? (
          <CardBody>
            <Hint>No returns against this invoice.</Hint>
          </CardBody>
        ) : (
          <DataTable
            label="Returns to the supplier"
            rows={detail.returns}
            rowKey={(r) => r.id}
            columns={[
              { key: 'number', header: 'Return', cell: (r) => r.return_number },
              { key: 'item', header: 'Item', cell: (r) => `${r.item_name} · batch ${r.batch_number}` },
              { key: 'quantity', header: 'Qty', align: 'right', cell: (r) => formatQuantity(r.quantity) },
              { key: 'total', header: 'Credit', align: 'right', cell: (r) => <MoneyText value={r.total} /> },
              { key: 'reason', header: 'Reason', cell: (r) => r.reason },
              { key: 'date', header: 'Date', cell: (r) => formatDate(r.returned_on) },
            ]}
          />
        )}
      </Card>
      <Card>
        <CardHead title="Payments applied" />
        {detail.allocations.filter((a) => a.is_active).length === 0 ? (
          <CardBody>
            <Hint>No payment is applied to this invoice.</Hint>
          </CardBody>
        ) : (
          <DataTable
            label="Payments applied"
            rows={detail.allocations.filter((a) => a.is_active)}
            rowKey={(a) => a.id}
            columns={[
              { key: 'number', header: 'Payment', cell: (a) => a.payment_number },
              { key: 'date', header: 'Date', cell: (a) => formatDate(a.paid_on) },
              { key: 'amount', header: 'Applied', align: 'right', cell: (a) => <MoneyText value={a.amount} /> },
            ]}
          />
        )}
      </Card>
      {open?.kind === 'cancel' ? (
        <CancelInvoiceDialog
          invoice={inv}
          onClose={() => setOpen(null)}
          onDone={() => {
            setOpen(null)
            setFlash("The invoice was cancelled. Its stock was taken off and the supplier's ledger was reversed.")
          }}
        />
      ) : null}
      {open?.kind === 'return' ? (
        <ReturnDialog
          supplierId={inv.supplier_id}
          supplierName={inv.supplier_name}
          initial={{ invoiceId: inv.id, lineId: open.lineId }}
          onClose={() => setOpen(null)}
          onDone={(message) => {
            setOpen(null)
            setFlash(message)
          }}
        />
      ) : null}
    </>
  )
}
