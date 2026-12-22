import { Link, useParams } from 'react-router'
import { Card, CardHead } from '../../components/ui/Card'
import { DataTable, RowActions } from '../../components/ui/DataTable'
import { Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { printKindOf, useHistory } from './billingApi'
import { rupees } from '../../lib/money'
import { StatusBadge } from './parts'
import { PrintDocumentActions } from './prints/PrintDocumentActions'

// Patient bills (PRD #95 req. 12; REQ-BIL-004): the patient's bills, payments and refunds with status and balance, each
// printable (and saved as PDF through the browser's print).

export function PatientBillsPage() {
  const { can } = useAuth()
  const history = useHistory(Number(useParams().patientId))
  if (history.isPending) return <LoadingState label="Loading the bills…" />
  if (history.isError) return <ErrorState message={history.error.message} onRetry={() => void history.refetch()} />
  const h = history.data
  const printable = can('billing.print')
  const none = h.bills.length === 0 && h.payments.length === 0 && h.refunds.length === 0
  return (
    <>
      <PageHeader title={`Bills · ${h.patient.full_name}`} description={`${h.patient.patient_number} · bills, payments and refunds`} />
      <Note tone="info">{`Outstanding: ${rupees(h.outstanding)} · On account: ${rupees(h.on_account)}`}</Note>
      {none ? (
        <Card>
          <EmptyState title="No bills yet" icon="bill">
            Bills, payments and refunds of this patient appear here.
          </EmptyState>
        </Card>
      ) : (
        <>
          <Card>
            <CardHead title="Bills" />
            <DataTable
              label="Bills"
              rows={h.bills}
              rowKey={(b) => b.id}
              muted={(b) => b.status === 'cancelled'}
              columns={[
                { key: 'bill', header: 'Bill', cell: (b) => <Link to={`/reception/billing/bills/${b.id}`}>{b.bill_number}</Link> },
                { key: 'date', header: 'Date', cell: (b) => formatDate(b.bill_date) },
                { key: 'status', header: 'Status', cell: (b) => <StatusBadge status={b.status} /> },
                { key: 'total', header: 'Total', align: 'right', cell: (b) => rupees(b.total) },
                { key: 'balance', header: 'Balance', align: 'right', cell: (b) => rupees(b.balance) },
                { key: 'print', header: 'Print', hideHeader: true, cell: (b) => (printable ? <RowActions><PrintDocumentActions kind={printKindOf(b.kind)} id={b.id} label={`bill ${b.bill_number}`} /></RowActions> : null) },
              ]}
            />
          </Card>
          <Card>
            <CardHead title="Payments" />
            <DataTable
              label="Payments"
              rows={h.payments}
              rowKey={(p) => p.id}
              empty={<EmptyState title="No payments">Payments appear here.</EmptyState>}
              columns={[
                { key: 'receipt', header: 'Receipt', cell: (p) => p.receipt_number },
                { key: 'date', header: 'Date', cell: (p) => formatDate(p.paid_on) },
                { key: 'modes', header: 'Modes', cell: (p) => p.modes.join(', ') },
                { key: 'amount', header: 'Amount', align: 'right', cell: (p) => rupees(p.amount) },
                { key: 'left', header: 'Unapplied', align: 'right', cell: (p) => rupees(p.on_account) },
                { key: 'print', header: 'Print', hideHeader: true, cell: (p) => (printable ? <RowActions><PrintDocumentActions kind="receipt" id={p.id} label={`receipt ${p.receipt_number}`} /></RowActions> : null) },
              ]}
            />
          </Card>
          <Card>
            <CardHead title="Refunds" />
            <DataTable
              label="Refunds"
              rows={h.refunds}
              rowKey={(r) => r.id}
              empty={<EmptyState title="No refunds">Refunds appear here.</EmptyState>}
              columns={[
                { key: 'no', header: 'Refund', cell: (r) => r.refund_number },
                { key: 'date', header: 'Date', cell: (r) => formatDate(r.refunded_on) },
                { key: 'bill', header: 'Bill', cell: (r) => r.bill_number },
                { key: 'mode', header: 'Mode', cell: (r) => r.mode },
                { key: 'amount', header: 'Amount', align: 'right', cell: (r) => rupees(r.amount) },
                { key: 'print', header: 'Print', hideHeader: true, cell: (r) => (printable ? <RowActions><PrintDocumentActions kind="refund_note" id={r.id} label={`refund note ${r.refund_number}`} /></RowActions> : null) },
              ]}
            />
          </Card>
        </>
      )}
    </>
  )
}
