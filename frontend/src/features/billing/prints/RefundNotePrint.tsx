import { Detail, DetailList } from '../../../components/ui/Detail'
import { PrintSheet } from '../../../components/ui/PrintSheet'
import { formatDate } from '../../../lib/format'
import { money } from '../../masters/mastersApi'
import { Block, PrintFooterBlock, PrintHead, PrintMarkRow, PrintTitle } from './shared'
import { patientName } from './printText'
import type { RefundNotePrint as RefundNotePrintData } from './printsApi'

// The refund note (Master PRD §10.1.7; PRD #95 req. 15, 16, 18), in the receipt's layout: the refund number and
// date, to whom, the original bill, the amount in figures and words, the reason, the mode and who approved it.
// Every value is the one the server stored.

export function RefundNotePrint({ data, onLogoSettled }: { data: RefundNotePrintData; onLogoSettled?: () => void }) {
  const p = data.patient
  return (
    <PrintSheet label="Refund note" paper={data.paper_size}>
      <PrintMarkRow marks={data.marks} />
      <PrintHead header={data.header} clinicType={data.clinic_type} onLogoSettled={onLogoSettled} />
      <PrintTitle title={data.title} />
      <Block title="Refund">
        <DetailList>
          <Detail label="Refund number">
            <b>{data.refund.refund_number}</b>
          </Detail>
          <Detail label="Date">{formatDate(data.refund.date)}</Detail>
        </DetailList>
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
      <Block title="Original bill">
        <DetailList>
          <Detail label="Bill number">{data.bill.bill_number}</Detail>
          <Detail label="Bill date">{formatDate(data.bill.bill_date)}</Detail>
          <Detail label="Bill total">{money(data.bill.total)}</Detail>
        </DetailList>
      </Block>
      <Block title="Refund details">
        <DetailList>
          <Detail label="Amount">{money(data.amount)}</Detail>
          <Detail label="In words">{data.total_in_words}</Detail>
          <Detail label="Reason" wide>
            {data.reason}
          </Detail>
          <Detail label="Mode">{[data.mode, data.reference ? `Reference ${data.reference}` : null].filter(Boolean).join(' · ')}</Detail>
        </DetailList>
      </Block>
      <PrintFooterBlock footer={data.footer} people={[['Approved by', data.approved_by]]} />
    </PrintSheet>
  )
}
