import { useState } from 'react'
import { Link } from 'react-router'
import { Card, CardHead } from '../../components/ui/Card'
import { CardBody } from '../../components/ui/Card'
import { DataTable, SubText } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { MoneyText } from '../../components/ui/MoneyText'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { Select } from '../../components/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { useDebounced } from '../reception/receptionApi'
import { PurchaseEntry } from './PurchaseEntry'
import { PERMISSION, STATUS_LABEL, useInvoices, usePharmacyOptions, type InvoiceRow } from './pharmacyApi'
import { InvoiceStatusBadge } from './pharmacyParts'

// Pharmacy › Purchases (PRD #86 req. 2, 13; prototype "Supplier invoices"): the supplier invoice entry above the list of
// invoices and dues, as the prototype lays the page out. The entry shows only with pharmacy.purchases.manage (the server
// checks the right on every action).

const CHIPS = ['all', 'due', 'overdue', 'part_paid', 'paid', 'cancelled']

export function PurchasesPage() {
  const { can } = useAuth()
  const options = usePharmacyOptions()
  const [status, setStatus] = useState('all')
  const [supplier, setSupplier] = useState('')
  const [text, setText] = useState('')
  const [page, setPage] = useState(1)
  const [flash, setFlash] = useState<string | null>(null)
  const q = useDebounced(text.trim())
  const list = useInvoices({ status, supplier_id: supplier, q, page })
  const change = (apply: () => void) => {
    apply()
    setPage(1)
  }
  return (
    <>
      <PageHeader title="Purchases" description="Enter the supplier's bill line by line; stock is added by batch and expiry" />
      {flash ? <Note tone="ok">{flash}</Note> : null}
      {can(PERMISSION.manage) ? (
        <PurchaseEntry onSaved={(invoice) => setFlash(`Invoice ${invoice.invoice_number} was saved as ${invoice.entry_number}. Stock was added.`)} />
      ) : null}
      <Card>
        <CardHead title="Supplier invoices" />
        <CardBody>
          <Select
            label="Filter by supplier"
            value={supplier}
            onChange={(e) => change(() => setSupplier(e.target.value))}
            options={[{ value: '', label: 'All suppliers' }, ...(options.data?.suppliers ?? []).map((s) => ({ value: s.id, label: s.name }))]}
          />
        </CardBody>
        <FilterBar
          searchLabel="Search invoice or supplier"
          search={text}
          onSearch={(v) => change(() => setText(v))}
          chips={CHIPS.map((c) => ({ value: c, label: c === 'all' ? 'All' : (STATUS_LABEL[c] ?? c) }))}
          filter={status}
          onFilter={(v) => change(() => setStatus(v))}
          shown={list.data?.items.length ?? 0}
          unit={['invoice', 'invoices']}
        />
        {list.isPending ? (
          <LoadingState label="Loading the invoices…" />
        ) : list.isError ? (
          <ErrorState title="The invoices could not be loaded" message={list.error.message} onRetry={() => void list.refetch()} />
        ) : list.data.items.length === 0 ? (
          <EmptyState title="No supplier invoices here" icon="file">
            Nothing matches this status, supplier and search.
          </EmptyState>
        ) : (
          <>
            <DataTable
              label="Supplier invoices"
              rows={list.data.items}
              rowKey={(i) => i.id}
              columns={[
                {
                  key: 'entry',
                  header: 'Entry number',
                  cell: (i: InvoiceRow) => <Link to={`/pharmacy/purchases/${i.id}`}>{i.entry_number}</Link>,
                },
                { key: 'invoice', header: 'Invoice', cell: (i: InvoiceRow) => <SubText narrow text={i.invoice_number} sub={`${i.lines ?? 0} ${i.lines === 1 ? 'line' : 'lines'}`} /> },
                { key: 'supplier', header: 'Supplier', cell: (i: InvoiceRow) => i.supplier_name },
                { key: 'date', header: 'Date', cell: (i: InvoiceRow) => formatDate(i.invoice_date) },
                { key: 'amount', header: 'Amount', align: 'right', cell: (i: InvoiceRow) => <MoneyText value={i.grand_total} /> },
                { key: 'outstanding', header: 'Outstanding', align: 'right', cell: (i: InvoiceRow) => <MoneyText value={i.status === 'cancelled' ? null : i.outstanding} /> },
                { key: 'due', header: 'Due', cell: (i: InvoiceRow) => (i.due_date ? formatDate(i.due_date) : <Hint>No credit period</Hint>) },
                { key: 'status', header: 'Status', cell: (i: InvoiceRow) => <InvoiceStatusBadge status={i.status} /> },
              ]}
            />
            {list.data.total > list.data.page_size ? (
              <Pager page={page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} unit={['invoice', 'invoices']} />
            ) : null}
          </>
        )}
      </Card>
    </>
  )
}
