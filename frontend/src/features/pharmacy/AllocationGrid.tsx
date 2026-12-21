import { Button } from '../../components/ui/Button'
import { DataTable } from '../../components/ui/DataTable'
import { MoneyText } from '../../components/ui/MoneyText'
import { Hint } from '../../components/ui/Misc'
import { TextField } from '../../components/ui/TextField'
import { formatDate } from '../../lib/format'
import { settleOldestFirst } from '../../lib/money'
import { oldestFirst, type OpenInvoice } from './pharmacyApi'

/** An amount to apply to each open invoice, with "Settle oldest first" filling them from the payment. */
export function AllocationGrid({
  invoices,
  amount,
  values,
  errors,
  onChange,
}: {
  invoices: OpenInvoice[]
  /** The payment amount (or what is left on account) the grid spreads. */
  amount: string
  values: Record<number, string>
  errors: Record<number, string>
  onChange: (values: Record<number, string>) => void
}) {
  const sorted = oldestFirst(invoices)
  const settle = () => {
    const filled = settleOldestFirst(
      amount,
      sorted.map((i) => i.outstanding),
    )
    onChange(Object.fromEntries(sorted.map((i, k) => [i.id, filled[k] ?? ''])))
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Hint>Apply the payment to one or more open invoices. What is not applied stays on account.</Hint>
        <Button size="sm" disabled={sorted.length === 0} onClick={settle}>
          Settle oldest first
        </Button>
      </div>
      {sorted.length === 0 ? (
        <Hint>This supplier has no open invoices.</Hint>
      ) : (
        <DataTable
          label="Apply to invoices"
          rows={sorted}
          rowKey={(i) => i.id}
          columns={[
            { key: 'invoice', header: 'Invoice', cell: (i: OpenInvoice) => i.invoice_number },
            { key: 'due', header: 'Due', cell: (i: OpenInvoice) => (i.due_date ? formatDate(i.due_date) : '—') },
            { key: 'outstanding', header: 'Outstanding', align: 'right', cell: (i: OpenInvoice) => <MoneyText value={i.outstanding} /> },
            {
              key: 'apply',
              header: 'Apply',
              cell: (i: OpenInvoice) => (
                <TextField
                  hideLabel
                  label={`Apply to ${i.invoice_number}`}
                  inputMode="decimal"
                  value={values[i.id] ?? ''}
                  error={errors[i.id]}
                  onChange={(e) => onChange({ ...values, [i.id]: e.target.value })}
                />
              ),
            },
          ]}
        />
      )}
    </div>
  )
}
