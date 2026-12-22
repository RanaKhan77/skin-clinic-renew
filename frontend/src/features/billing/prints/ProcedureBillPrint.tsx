import { AmountList, AmountRow, Detail, DetailList } from '../../../components/ui/Detail'
import { DataTable, SubText } from '../../../components/ui/DataTable'
import { PrintSheet } from '../../../components/ui/PrintSheet'
import { formatDate } from '../../../lib/format'
import { money } from '../../masters/mastersApi'
import { Block, PaymentFacts, PrintFooterBlock, PrintHead, PrintMarkRow, PrintTitle } from './shared'
import { ageAndSex, cessLabel, clinicalTypeLabel, patientName, percent, taxRowKey } from './printText'
import type { BillPrint, PrintLine } from './printsApi'

// The procedure bill (Master PRD §10.1.2; PRD #95 req. 3, 18): patient and bill details, the lines, the totals,
// the payments received and the footer. The shaded additions are the journey on each line, the corporate
// discount's name, the payments received with their mode and the balance due. Every value is the stored one.

export function ProcedureBillPrint({ data, onLogoSettled }: { data: BillPrint; onLogoSettled?: () => void }) {
  const p = data.patient
  const t = data.totals
  const pay = data.payment
  return (
    <PrintSheet label="Procedure bill" paper={data.paper_size} pageNumbers>
      <PrintMarkRow marks={data.marks} />
      <PrintHead header={data.header} clinicType={data.clinic_type} onLogoSettled={onLogoSettled} />
      <PrintTitle title={data.title} editedOn={data.marks.edited_on} />
      <Block title="Patient">
        <DetailList>
          <Detail label="Name">{patientName(p)}</Detail>
          <Detail label="Patient ID">{p.patient_number}</Detail>
          <Detail label="Age and sex">{ageAndSex(p)}</Detail>
          <Detail label="Address" wide>
            {p.address}
          </Detail>
          <Detail label="Contact">{p.mobile}</Detail>
          <Detail label="OP number">{data.visit.visit_number}</Detail>
          <Detail label="Bill number">
            <b>{data.bill.bill_number}</b>
          </Detail>
          <Detail label="Date">{formatDate(data.bill.bill_date)}</Detail>
          <Detail label="Clinic GSTIN">{data.header.gstin}</Detail>
        </DetailList>
      </Block>
      <Block title="Lines">
        <DataTable<PrintLine>
          label="Procedure lines"
          rows={data.lines}
          rowKey={(l) => l.no}
          empty="No lines."
          columns={[
            { key: 'no', header: 'No.', cell: (l) => l.no },
            {
              key: 'name',
              header: 'Treatment',
              cell: (l) => (
                <SubText
                  text={l.name}
                  sub={[l.hsn_sac ? `HSN/SAC ${l.hsn_sac}` : null, l.journey ? `Journey: ${l.journey}` : null, l.corporate_discount_name ? `Corporate discount: ${l.corporate_discount_name}` : null].filter(Boolean).join(' · ')}
                />
              ),
            },
            { key: 'comment', header: 'Comments', cell: (l) => l.comment },
            { key: 'type', header: 'Type', cell: (l) => clinicalTypeLabel(l.clinical_type) },
            { key: 'rate', header: 'Rate', cell: (l) => money(l.gross), align: 'right' },
            { key: 'discount', header: 'Discount', cell: (l) => money(l.discount), align: 'right' },
            { key: 'after', header: 'Rate after discount', cell: (l) => money(l.after_discount), align: 'right' },
            { key: 'gstpct', header: 'GST %', cell: (l) => percent(l.gst_pct), align: 'right' },
            { key: 'gst', header: 'GST amount', cell: (l) => money(l.gst_amount), align: 'right' },
            { key: 'total', header: 'Total', cell: (l) => money(l.amount), align: 'right' },
          ]}
        />
      </Block>
      <Block title="Totals">
        <AmountList>
          <AmountRow label="Total rate">{money(t.total_rate)}</AmountRow>
          <AmountRow label="Total discount">{money(t.total_discount)}</AmountRow>
          <AmountRow label="Non-taxable amount">{money(t.non_taxable)}</AmountRow>
          <AmountRow label="Taxable amount">{money(t.taxable)}</AmountRow>
          {t.tax_rows.map((row) => (
            <AmountRow key={`cgst-${taxRowKey(row)}`} label={`CGST (${percent(row.cgst_pct)})`}>
              {money(row.cgst)}
            </AmountRow>
          ))}
          {t.tax_rows.map((row) => (
            <AmountRow key={`sgst-${taxRowKey(row)}`} label={`SGST (${percent(row.sgst_pct)})`}>
              {money(row.sgst)}
            </AmountRow>
          ))}
          <AmountRow label="Total GST">{money(t.total_gst)}</AmountRow>
          {t.cess ? <AmountRow label={cessLabel(t.tax_rows)}>{money(t.cess)}</AmountRow> : null}
          {t.round_off ? <AmountRow label="Round-off">{money(t.round_off)}</AmountRow> : null}
          <AmountRow label="Final amount">{money(t.total)}</AmountRow>
        </AmountList>
        <p className="m-0">{data.total_in_words}</p>
      </Block>
      <Block title="Payments received">
        <PaymentFacts pay={pay} />
      </Block>
      <PrintFooterBlock footer={data.footer} />
    </PrintSheet>
  )
}
