import { AmountList, AmountRow, Detail, DetailList } from '../../../components/ui/Detail'
import { DataTable, SubText } from '../../../components/ui/DataTable'
import { Hint } from '../../../components/ui/Misc'
import { PrintSheet } from '../../../components/ui/PrintSheet'
import { formatDate } from '../../../lib/format'
import { money } from '../../masters/mastersApi'
import { Block, PrintFooterBlock, PrintHead, PrintMarkRow, PrintTitle } from './shared'
import { ageAndSex, clinicalTypeLabel, patientName, percent } from './printText'
import type { ConsolidatedPrint, PrintLine } from './printsApi'

// The consolidated bill of a visit (Master PRD §10.1.4; PRD #95 req. 4, 18): a print made from the visit's bills
// that are not cancelled. It is no bill of its own: it has no number and the server takes none. The blocks are
// patient, consultation, procedures (with their journeys), pharmacy (empty until the pharmacy bill), the total to
// pay in figures and words, and the declaration and terms.

function LineTable({ label, lines }: { label: string; lines: PrintLine[] }) {
  return (
    <DataTable<PrintLine>
      label={label}
      rows={lines}
      rowKey={(l) => `${l.bill_number}-${l.no}`}
      columns={[
        { key: 'name', header: 'Procedure', cell: (l) => <SubText text={l.name} sub={l.journey ? `Journey: ${l.journey}` : undefined} /> },
        { key: 'type', header: 'Type', cell: (l) => clinicalTypeLabel(l.clinical_type) },
        { key: 'rate', header: 'Rate', cell: (l) => money(l.gross), align: 'right' },
        { key: 'discount', header: 'Discount', cell: (l) => money(l.discount), align: 'right' },
        { key: 'after', header: 'After discount', cell: (l) => money(l.after_discount), align: 'right' },
        { key: 'gstpct', header: 'GST %', cell: (l) => percent(l.gst_pct), align: 'right' },
        { key: 'gst', header: 'GST', cell: (l) => money(l.gst_amount), align: 'right' },
        { key: 'total', header: 'Total', cell: (l) => money(l.amount), align: 'right' },
        { key: 'comment', header: 'Comments', cell: (l) => l.comment },
      ]}
    />
  )
}

export function ConsolidatedBillPrint({ data, onLogoSettled }: { data: ConsolidatedPrint; onLogoSettled?: () => void }) {
  const p = data.patient
  const c = data.consultation
  return (
    <PrintSheet label="Consolidated bill" paper={data.paper_size} pageNumbers>
      <PrintMarkRow marks={data.marks} />
      <PrintHead header={data.header} clinicType={data.clinic_type} onLogoSettled={onLogoSettled} />
      <PrintTitle title={data.title} />
      <Block title="Patient">
        <DetailList>
          <Detail label="Patient ID">{p.patient_number}</Detail>
          <Detail label="Name">{patientName(p)}</Detail>
          <Detail label="Age and sex">{ageAndSex(p)}</Detail>
          <Detail label="Address" wide>
            {p.address}
          </Detail>
          <Detail label="Contact">{p.mobile}</Detail>
          <Detail label="Date">{formatDate(data.date)}</Detail>
        </DetailList>
      </Block>
      <Block title="Consultation">
        <DetailList>
          <Detail label="Consultation type">{c.visit_type}</Detail>
          <Detail label="Consultation charge">{money(c.consultation_charge)}</Detail>
          <Detail label="Department">{c.department}</Detail>
          <Detail label="Doctor">{c.doctor}</Detail>
          <Detail label="Registration charge">{money(c.registration_charge)}</Detail>
          <Detail label="SGST">{money(c.sgst)}</Detail>
          <Detail label="CGST">{money(c.cgst)}</Detail>
        </DetailList>
      </Block>
      <Block title="Procedures">
        {data.procedures.lines.length === 0 ? <Hint>No procedures billed.</Hint> : <LineTable label="Procedures" lines={data.procedures.lines} />}
        <AmountList>
          <AmountRow label="Total discount">{money(data.procedures.total_discount)}</AmountRow>
        </AmountList>
      </Block>
      <Block title="Pharmacy">
        {data.pharmacy.lines.length === 0 ? <Hint>No medicines billed.</Hint> : <LineTable label="Pharmacy" lines={data.pharmacy.lines} />}
      </Block>
      <Block title="Total">
        <AmountList>
          {data.round_off ? <AmountRow label="Round-off">{money(data.round_off)}</AmountRow> : null}
          <AmountRow label="Total amount to pay">{money(data.total_to_pay)}</AmountRow>
        </AmountList>
        <p className="m-0">{data.total_in_words}</p>
      </Block>
      <PrintFooterBlock footer={data.footer} />
    </PrintSheet>
  )
}
