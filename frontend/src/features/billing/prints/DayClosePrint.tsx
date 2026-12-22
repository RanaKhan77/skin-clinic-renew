import { AmountList, AmountRow, Detail, DetailList } from '../../../components/ui/Detail'
import { PrintSheet } from '../../../components/ui/PrintSheet'
import { formatDate } from '../../../lib/format'
import { money } from '../../masters/mastersApi'
import { Block, PrintFooterBlock, PrintHead, PrintMarkRow, PrintTitle } from './shared'
import type { DayClosePrint as DayClosePrintData } from './printsApi'

// The day close (Master PRD §10.1.7; PRD #95 req. 17, 18): the opening cash, the collections by mode, the refunds, the
// expenses by head and by mode, the expected and the counted cash, the difference with its reason and who closed
// the day. Every figure is the one stored when the day was closed; nothing is added up here.

export function DayClosePrint({ data, onLogoSettled }: { data: DayClosePrintData; onLogoSettled?: () => void }) {
  return (
    <PrintSheet label="Day close" paper={data.paper_size}>
      <PrintMarkRow marks={data.marks} />
      <PrintHead header={data.header} clinicType={data.clinic_type} onLogoSettled={onLogoSettled} />
      <PrintTitle title={data.title} />
      <Block title="Day">
        <DetailList>
          <Detail label="Date">
            <b>{formatDate(data.day.date)}</b>
          </Detail>
        </DetailList>
      </Block>
      <Block title="Opening cash">
        <AmountList>
          <AmountRow label={data.opening_source === 'entered' ? 'Entered' : 'Carried from the previous close'}>{money(data.opening_cash)}</AmountRow>
        </AmountList>
      </Block>
      <Block title="Collections by mode">
        <AmountList>
          {data.collections.map((row) => (
            <AmountRow key={row.mode} label={row.mode}>
              {money(row.amount)}
            </AmountRow>
          ))}
          <AmountRow label="Total collected">{money(data.collected)}</AmountRow>
        </AmountList>
      </Block>
      <Block title="Refunds">
        <AmountList>
          {data.refunds.map((row) => (
            <AmountRow key={row.mode} label={row.mode}>
              {money(row.amount)}
            </AmountRow>
          ))}
          <AmountRow label="Total refunded">{money(data.refunded)}</AmountRow>
        </AmountList>
      </Block>
      <Block title="Expenses">
        <AmountList>
          {data.expenses_by_head.map((row) => (
            <AmountRow key={row.head} label={row.head}>
              {money(row.amount)}
            </AmountRow>
          ))}
          <AmountRow label="Total expenses">{money(data.expenses)}</AmountRow>
          {data.expenses_by_mode.map((row) => (
            <AmountRow key={row.mode} label={`Paid by ${row.mode}`}>
              {money(row.amount)}
            </AmountRow>
          ))}
        </AmountList>
      </Block>
      <Block title="Closing cash">
        <AmountList>
          <AmountRow label="Expected cash">{money(data.expected_cash)}</AmountRow>
          <AmountRow label="Counted cash">{money(data.counted_cash)}</AmountRow>
          <AmountRow label="Difference">{money(data.difference)}</AmountRow>
        </AmountList>
        {data.difference_reason ? (
          <DetailList>
            <Detail label="Reason" wide>
              {data.difference_reason}
            </Detail>
          </DetailList>
        ) : null}
      </Block>
      <PrintFooterBlock footer={data.footer} people={[['Closed by', data.closed_by]]} />
    </PrintSheet>
  )
}
