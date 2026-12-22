import { AmountList, AmountRow, Detail, DetailList } from '../../../components/ui/Detail'
import { DataTable } from '../../../components/ui/DataTable'
import { Hint } from '../../../components/ui/Misc'
import { PrintSheet } from '../../../components/ui/PrintSheet'
import { formatDate } from '../../../lib/format'
import { money } from '../../masters/mastersApi'
import { Block, PrintFooterBlock, PrintHead, PrintMarkRow, PrintTitle } from './shared'
import { patientName } from './printText'
import type { ReceiptPrint as ReceiptPrintData } from './printsApi'

// The payment receipt (Master PRD §10.1.5; PRD #95 req. 16, 18): receipt number, date and "Received with thanks
// the sum of Rupees … Only"; to whom; the payment's description, modes with their references and the amount; and
// the shaded additions: each bill settled with the amount applied and the bill's balance after it, the balance
// after the payment and what stays on account. Every value is the one the server stored; nothing is added up here.

type SettledBill = ReceiptPrintData['bills'][number]

export function ReceiptPrint({ data, onLogoSettled }: { data: ReceiptPrintData; onLogoSettled?: () => void }) {
  const p = data.patient
  return (
    <PrintSheet label="Payment receipt" paper={data.paper_size}>
      <PrintMarkRow marks={data.marks} />
      <PrintHead header={data.header} clinicType={data.clinic_type} onLogoSettled={onLogoSettled} />
      <PrintTitle title={data.title} />
      <Block title="Receipt">
        <DetailList>
          <Detail label="Receipt number">
            <b>{data.receipt.receipt_number}</b>
          </Detail>
          <Detail label="Date">{formatDate(data.receipt.date)}</Detail>
        </DetailList>
        <p className="m-0">{data.received_with_thanks}</p>
      </Block>
      <Block title="To">
        <DetailList>
          <Detail label="Name">{patientName(p)}</Detail>
          <Detail label="Address" wide>
            {p.address}
          </Detail>
          <Detail label="Contact number">{p.mobile}</Detail>
        </DetailList>
      </Block>
      <Block title="Payment">
        <DetailList>
          <Detail label="Description" wide>
            {data.description}
          </Detail>
        </DetailList>
        <Hint>Payment mode</Hint>
        <AmountList>
          {data.modes.map((m, index) => (
            <AmountRow key={`${index}-${m.mode}`} label={m.mode} note={m.reference ? `Reference ${m.reference}` : undefined}>
              {money(m.amount)}
            </AmountRow>
          ))}
          <AmountRow label="Amount">{money(data.amount)}</AmountRow>
        </AmountList>
      </Block>
      <Block title="Bills settled">
        <DataTable<SettledBill>
          label="Bills settled"
          rows={data.bills}
          rowKey={(b) => b.allocation_id}
          empty="No bill was settled by this payment."
          columns={[
            { key: 'bill', header: 'Bill number', cell: (b) => b.bill_number },
            { key: 'date', header: 'Bill date', cell: (b) => formatDate(b.bill_date) },
            { key: 'applied', header: 'Amount applied', cell: (b) => money(b.applied), align: 'right' },
            { key: 'after', header: 'Balance after', cell: (b) => money(b.balance_after), align: 'right' },
          ]}
        />
        <AmountList>
          <AmountRow label="Balance after this payment">{money(data.balance_after)}</AmountRow>
          <AmountRow label="On account">{money(data.on_account)}</AmountRow>
        </AmountList>
      </Block>
      <PrintFooterBlock footer={data.footer} people={[['Received by', data.received_by]]} />
    </PrintSheet>
  )
}
