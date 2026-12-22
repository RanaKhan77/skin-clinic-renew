import { AmountList, AmountRow, Detail, DetailList } from '../../../components/ui/Detail'
import { PrintSheet } from '../../../components/ui/PrintSheet'
import { formatDate, formatTime } from '../../../lib/format'
import { money } from '../../masters/mastersApi'
import { Block, PaymentFacts, PrintFooterBlock, PrintHead, PrintMarkRow, PrintTitle } from './shared'
import { ageAndSex, cessLabel, patientName, percent, taxRowKey } from './printText'
import type { BillPrint } from './printsApi'

// The OP / consultation bill (Master PRD §10.1.1; PRD #95 req. 2, 18): an A4 or A5 sheet printed through the
// browser. It replaces the OP slip for a billed visit. The blocks follow the print's order: patient, visit,
// charges, tax, total, payment, footer; the shaded additions (SAC code, round-off, balance due, next appointment)
// sit in the block they belong to. Every value is the one the server stored.

const FEE_LABEL: Record<string, string> = { registration: 'Registration fee', consultation: 'Consultation charge' }

export function ConsultationBillPrint({ data, onLogoSettled }: { data: BillPrint; onLogoSettled?: () => void }) {
  const p = data.patient
  const t = data.totals
  const pay = data.payment
  const next = data.next_appointment
  return (
    <PrintSheet label="Consultation bill" paper={data.paper_size} pageNumbers>
      <PrintMarkRow marks={data.marks} />
      <PrintHead header={data.header} clinicType={data.clinic_type} onLogoSettled={onLogoSettled} />
      <PrintTitle title={data.title} editedOn={data.marks.edited_on} />
      <Block title="Patient">
        <DetailList>
          <Detail label="Patient ID">{p.patient_number}</Detail>
          <Detail label="Name">{patientName(p)}</Detail>
          <Detail label="Age and sex">{ageAndSex(p)}</Detail>
          <Detail label="Address" wide>
            {p.address}
          </Detail>
          <Detail label="Contact number">{p.mobile}</Detail>
        </DetailList>
      </Block>
      <Block title="Visit">
        <DetailList>
          <Detail label="OP number">{data.visit.visit_number}</Detail>
          <Detail label="Bill number">
            <b>{data.bill.bill_number}</b>
          </Detail>
          <Detail label="Date">{formatDate(data.bill.bill_date)}</Detail>
          <Detail label="Department">{data.visit.department}</Detail>
          <Detail label="Doctor">{data.visit.doctor}</Detail>
          <Detail label="Consultation type">{data.visit.visit_type}</Detail>
        </DetailList>
      </Block>
      <Block title="Charges">
        <AmountList>
          {data.lines.map((line) => (
            <AmountRow key={line.no} label={FEE_LABEL[line.item_kind] ?? line.name} note={line.hsn_sac ? `SAC ${line.hsn_sac}` : undefined}>
              {money(line.taxable)}
            </AmountRow>
          ))}
        </AmountList>
      </Block>
      <Block title="Tax">
        <AmountList>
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
        </AmountList>
      </Block>
      <Block title="Total">
        <AmountList>
          {t.round_off ? <AmountRow label="Round-off">{money(t.round_off)}</AmountRow> : null}
          <AmountRow label="Total amount">{money(t.total)}</AmountRow>
        </AmountList>
        <p className="m-0">{data.total_in_words}</p>
      </Block>
      <Block title="Payment">
        <PaymentFacts pay={pay} />
        {next ? <Detail label="Next appointment">{[formatDate(next.date), formatTime(next.time), next.doctor].filter(Boolean).join(' · ')}</Detail> : null}
      </Block>
      <PrintFooterBlock footer={data.footer} />
    </PrintSheet>
  )
}
