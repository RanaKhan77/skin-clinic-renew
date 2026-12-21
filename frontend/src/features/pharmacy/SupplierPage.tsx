import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { DataTable, RowActions } from '../../components/ui/DataTable'
import { AmountList, AmountRow, SummaryBox } from '../../components/ui/Detail'
import { MoneyText } from '../../components/ui/MoneyText'
import { Badge, Hint, Note, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { AllocateDialog, CancelPaymentDialog, PaymentDialog } from './PaymentDialogs'
import {
  formatQuantity, isZero, PERMISSION, query, useList,
  type Ledger, type LedgerEntry, type OpenInvoice, type Payment, type PaymentList, type ReturnList, type ReturnRow,
} from './pharmacyApi'
import { InvoiceStatusBadge } from './pharmacyParts'
import { ReturnDialog } from './ReturnDialog'

// Pharmacy › Suppliers › one supplier (PRD #86 req. 5, 6; REQ-PHA-008, REQ-PHA-009): what is owed, the open invoices with their due dates,
// the ledger with its running balance, the payments (apply what is on account, cancel) and the returns. A payment settles several
// invoices at once.

const ENTRY_LABEL: Record<string, string> = {
  invoice: 'Invoice',
  invoice_cancel: 'Invoice cancelled',
  payment: 'Payment',
  payment_cancel: 'Payment cancelled',
  return: 'Return',
  opening: 'Opening balance',
}

type Open = { kind: 'pay' } | { kind: 'return' } | { kind: 'allocate' | 'cancel'; payment: Payment } | null

export function SupplierPage() {
  const id = Number(useParams().supplierId)
  const [page, setPage] = useState(1)
  const ledger = useList<Ledger>('ledger', `/pharmacy/suppliers/${id}/ledger${query({ page })}`)
  if (ledger.isPending) return <LoadingState label="Loading the supplier…" />
  if (ledger.isError) return <ErrorState title="The supplier could not be loaded" message={ledger.error.message} onRetry={() => void ledger.refetch()} />
  return <SupplierView id={id} ledger={ledger.data} page={page} onPage={setPage} />
}

function SupplierView({ id, ledger, page, onPage }: { id: number; ledger: Ledger; page: number; onPage: (page: number) => void }) {
  const { can } = useAuth()
  const [open, setOpen] = useState<Open>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const payments = useList<PaymentList>('payments', `/pharmacy/supplier-payments${query({ supplier_id: id })}`)
  const returns = useList<ReturnList>('returns', `/pharmacy/returns${query({ supplier_id: id })}`)
  const supplier = ledger.supplier
  const done = (message: string) => {
    setOpen(null)
    setFlash(message)
  }
  return (
    <>
      <PageHeader
        title={supplier.name}
        description={
          <>
            <Link to="/pharmacy/suppliers">All suppliers</Link>
            {' · '}
            {supplier.credit_days ? `${supplier.credit_days} days credit` : 'No credit period'}
            {can('masters.view') || can('masters.pharmacy.manage') ? (
              <>
                {' · '}
                <Link to="/admin/masters">Edit supplier details in Masters</Link>
              </>
            ) : null}
          </>
        }
        actions={
          <>
            {can(PERMISSION.pay) ? (
              <Button variant="primary" onClick={() => setOpen({ kind: 'pay' })}>
                Record payment
              </Button>
            ) : null}
            {can(PERMISSION.manage) ? <Button onClick={() => setOpen({ kind: 'return' })}>Return to supplier</Button> : null}
          </>
        }
      />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      <Card>
        <CardBody>
          <SummaryBox label="Supplier balance">
            <AmountList>
              <AmountRow label="Balance owed">
                <MoneyText value={ledger.balance} />
              </AmountRow>
              <AmountRow label="Overdue">
                <MoneyText value={ledger.overdue} />
              </AmountRow>
              <AmountRow label="Credit on account">
                <MoneyText value={ledger.credit_on_account} />
              </AmountRow>
            </AmountList>
          </SummaryBox>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Open invoices" />
        {ledger.open_invoices.length === 0 ? (
          <EmptyState title="No open invoices" icon="check">
            Every invoice of this supplier is paid.
          </EmptyState>
        ) : (
          <DataTable
            label="Open invoices"
            rows={ledger.open_invoices}
            rowKey={(i) => i.id}
            columns={[
              { key: 'invoice', header: 'Invoice', cell: (i: OpenInvoice) => <Link to={`/pharmacy/purchases/${i.id}`}>{i.invoice_number}</Link> },
              { key: 'date', header: 'Date', cell: (i: OpenInvoice) => formatDate(i.invoice_date) },
              { key: 'due', header: 'Due', cell: (i: OpenInvoice) => (i.due_date ? formatDate(i.due_date) : <Hint>No credit period</Hint>) },
              { key: 'total', header: 'Amount', align: 'right', cell: (i: OpenInvoice) => <MoneyText value={i.grand_total} /> },
              { key: 'outstanding', header: 'Outstanding', align: 'right', cell: (i: OpenInvoice) => <MoneyText value={i.outstanding} /> },
              { key: 'status', header: 'Status', cell: (i: OpenInvoice) => <InvoiceStatusBadge status={i.status} /> },
            ]}
          />
        )}
      </Card>
      <Card>
        <CardHead title="Ledger" />
        {ledger.items.length === 0 ? (
          <EmptyState title="Nothing in the ledger yet" icon="list">
            Invoices, payments and returns of this supplier appear here.
          </EmptyState>
        ) : (
          <>
            <DataTable
              label="Ledger"
              rows={ledger.items}
              rowKey={(e) => e.id}
              columns={[
                { key: 'date', header: 'Date', cell: (e: LedgerEntry) => formatDate(e.entry_date) },
                { key: 'type', header: 'Entry', cell: (e: LedgerEntry) => ENTRY_LABEL[e.entry_type] ?? e.entry_type },
                { key: 'reference', header: 'Reference', cell: (e: LedgerEntry) => e.reference ?? '—' },
                { key: 'debit', header: 'Debit', align: 'right', cell: (e: LedgerEntry) => (isZero(e.debit) ? null : <MoneyText value={e.debit} />) },
                { key: 'credit', header: 'Credit', align: 'right', cell: (e: LedgerEntry) => (isZero(e.credit) ? null : <MoneyText value={e.credit} />) },
                { key: 'balance', header: 'Balance', align: 'right', cell: (e: LedgerEntry) => <MoneyText value={e.running_balance} /> },
              ]}
            />
            {ledger.total > ledger.page_size ? <Pager page={page} pageSize={ledger.page_size} total={ledger.total} onPage={onPage} unit={['entry', 'entries']} /> : null}
          </>
        )}
      </Card>
      <Card>
        <CardHead title="Payments" />
        {payments.isPending ? (
          <LoadingState label="Loading the payments…" />
        ) : payments.isError ? (
          <ErrorState title="The payments could not be loaded" message={payments.error.message} onRetry={() => void payments.refetch()} />
        ) : payments.data.items.length === 0 ? (
          <EmptyState title="No payments yet" icon="card">
            A payment can settle several invoices at once.
          </EmptyState>
        ) : (
          <DataTable
            label="Payments"
            rows={payments.data.items}
            rowKey={(p) => p.id}
            muted={(p) => p.status === 'cancelled'}
            columns={[
              { key: 'number', header: 'Payment', cell: (p: Payment) => p.payment_number },
              { key: 'date', header: 'Date', cell: (p: Payment) => formatDate(p.paid_on) },
              { key: 'mode', header: 'Mode', cell: (p: Payment) => p.payment_mode_name ?? '—' },
              { key: 'reference', header: 'Reference', cell: (p: Payment) => p.reference ?? '—' },
              { key: 'amount', header: 'Amount', align: 'right', cell: (p: Payment) => <MoneyText value={p.amount} /> },
              { key: 'account', header: 'On account', align: 'right', cell: (p: Payment) => (p.status === 'cancelled' ? null : <MoneyText value={p.unapplied} />) },
              { key: 'status', header: 'Status', cell: (p: Payment) => (p.status === 'cancelled' ? <Badge tone="grey">Cancelled</Badge> : <Badge tone="green">Recorded</Badge>) },
              {
                key: 'actions',
                header: 'Actions',
                hideHeader: true,
                align: 'right',
                cell: (p: Payment) =>
                  p.status === 'saved' && can(PERMISSION.pay) ? (
                    <RowActions>
                      {!isZero(p.unapplied) ? (
                        <Button size="sm" aria-label={`Allocate ${p.payment_number}`} onClick={() => setOpen({ kind: 'allocate', payment: p })}>
                          Allocate
                        </Button>
                      ) : null}
                      <Button size="sm" variant="danger" aria-label={`Cancel payment ${p.payment_number}`} onClick={() => setOpen({ kind: 'cancel', payment: p })}>
                        Cancel
                      </Button>
                    </RowActions>
                  ) : null,
              },
            ]}
          />
        )}
      </Card>
      <Card>
        <CardHead title="Returns" />
        {returns.isPending ? (
          <LoadingState label="Loading the returns…" />
        ) : returns.isError ? (
          <ErrorState title="The returns could not be loaded" message={returns.error.message} onRetry={() => void returns.refetch()} />
        ) : returns.data.items.length === 0 ? (
          <EmptyState title="No returns yet" icon="box">
            Stock returned to this supplier, with its credit, is listed here.
          </EmptyState>
        ) : (
          <DataTable
            label="Returns to the supplier"
            rows={returns.data.items}
            rowKey={(r) => r.id}
            columns={[
              { key: 'number', header: 'Return', cell: (r: ReturnRow) => r.return_number },
              { key: 'invoice', header: 'Invoice', cell: (r: ReturnRow) => r.invoice_number },
              { key: 'item', header: 'Item', cell: (r: ReturnRow) => `${r.item_name} · batch ${r.batch_number}` },
              { key: 'quantity', header: 'Qty', align: 'right', cell: (r: ReturnRow) => formatQuantity(r.quantity) },
              { key: 'total', header: 'Credit', align: 'right', cell: (r: ReturnRow) => <MoneyText value={r.total} /> },
              { key: 'reason', header: 'Reason', cell: (r: ReturnRow) => r.reason },
              { key: 'date', header: 'Date', cell: (r: ReturnRow) => formatDate(r.returned_on) },
            ]}
          />
        )}
      </Card>
      {open?.kind === 'pay' ? <PaymentDialog supplier={{ id, name: supplier.name }} invoices={ledger.open_invoices} onClose={() => setOpen(null)} onDone={done} /> : null}
      {open?.kind === 'allocate' ? <AllocateDialog payment={open.payment} invoices={ledger.open_invoices} onClose={() => setOpen(null)} onDone={done} /> : null}
      {open?.kind === 'cancel' ? <CancelPaymentDialog payment={open.payment} onClose={() => setOpen(null)} onDone={done} /> : null}
      {open?.kind === 'return' ? <ReturnDialog supplierId={id} supplierName={supplier.name} onClose={() => setOpen(null)} onDone={done} /> : null}
    </>
  )
}
