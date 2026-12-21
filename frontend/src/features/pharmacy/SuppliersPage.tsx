import { useState } from 'react'
import { Link } from 'react-router'
import { Card } from '../../components/ui/Card'
import { DataTable } from '../../components/ui/DataTable'
import { FilterBar } from '../../components/ui/FilterBar'
import { MoneyText } from '../../components/ui/MoneyText'
import { Hint, PageHeader } from '../../components/ui/Misc'
import { Pager } from '../../components/ui/Pager'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useDebounced } from '../reception/receptionApi'
import { query, useList, type SupplierList, type SupplierRow } from './pharmacyApi'

// Pharmacy › Suppliers (PRD #86 req. 6, 13; REQ-PHA-009): each supplier with what is owed, what is overdue and any credit on account
// at the user's branches. Supplier details (name, state, credit period) are edited in Admin › Masters, not here.

export function SuppliersPage() {
  const [text, setText] = useState('')
  const [page, setPage] = useState(1)
  const q = useDebounced(text.trim())
  const list = useList<SupplierList>('suppliers', `/pharmacy/suppliers${query({ q, page })}`)
  return (
    <>
      <PageHeader title="Suppliers" description="What is owed to each supplier, with its ledger, payments and returns" />
      <Card>
        <FilterBar
          searchLabel="Search suppliers"
          search={text}
          onSearch={(v) => {
            setText(v)
            setPage(1)
          }}
          shown={list.data?.items.length ?? 0}
          unit={['supplier', 'suppliers']}
        />
        {list.isPending ? (
          <LoadingState label="Loading the suppliers…" />
        ) : list.isError ? (
          <ErrorState title="The suppliers could not be loaded" message={list.error.message} onRetry={() => void list.refetch()} />
        ) : list.data.items.length === 0 ? (
          <EmptyState title="No suppliers here" icon="users">
            Nothing matches this search. Suppliers are added in Admin › Masters.
          </EmptyState>
        ) : (
          <>
            <DataTable
              label="Suppliers"
              rows={list.data.items}
              rowKey={(s) => s.id}
              muted={(s) => !s.is_active}
              columns={[
                { key: 'name', header: 'Supplier', cell: (s: SupplierRow) => <Link to={`/pharmacy/suppliers/${s.id}`}>{s.name}</Link> },
                { key: 'credit', header: 'Credit period', cell: (s: SupplierRow) => (s.credit_days ? `${s.credit_days} days` : <Hint>No credit period</Hint>) },
                { key: 'balance', header: 'Balance owed', align: 'right', cell: (s: SupplierRow) => <MoneyText value={s.balance} /> },
                { key: 'overdue', header: 'Overdue', align: 'right', cell: (s: SupplierRow) => <MoneyText value={s.overdue} /> },
                { key: 'credit_on_account', header: 'Credit on account', align: 'right', cell: (s: SupplierRow) => <MoneyText value={s.credit_on_account} /> },
              ]}
            />
            {list.data.total > list.data.page_size ? <Pager page={page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} unit={['supplier', 'suppliers']} /> : null}
          </>
        )}
      </Card>
    </>
  )
}
