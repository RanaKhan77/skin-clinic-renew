import type { ReactNode } from 'react'
import { Detail, DetailList } from '../../../components/ui/Detail'
import { Hint } from '../../../components/ui/Misc'
import { PrintMark } from '../../../components/ui/PrintMark'
import { SheetHeader } from '../../../components/ui/PrintSheet'
import { formatDate } from '../../../lib/format'
import { AmountList, AmountRow } from '../../../components/ui/Detail'
import { money } from '../../masters/mastersApi'
import type { PaymentBlock, PrintFooter, PrintHeaderData, PrintMarks, Stamp } from './printsApi'
import { STATUS_TEXT, stampText } from './printText'

// The parts every F-11 bill print shares: the stamps, the clinic's header, the patient's words and the footer.
// They show what the server sent; nothing here adds amounts up (REQ-PRT-007).

/** DUPLICATE on a copy after the first, CANCELLED (with its reason and date) on a cancelled bill and REOPENED (with
 *  its reason and day) on a day close that was reopened. */
export function PrintMarkRow({ marks }: { marks: PrintMarks }) {
  const cancelled = marks.cancelled
  const reopened = marks.reopened
  if (!marks.duplicate && !cancelled && !reopened) return null
  return (
    <div className="mb-2 flex flex-wrap justify-end gap-3">
      {marks.duplicate ? <PrintMark kind="duplicate" /> : null}
      {cancelled ? (
        <PrintMark kind="cancelled">{[cancelled.reason, cancelled.date ? formatDate(cancelled.date) : null].filter(Boolean).join(' · ')}</PrintMark>
      ) : null}
      {reopened ? (
        <PrintMark kind="reopened">{[reopened.reason, reopened.date ? formatDate(reopened.date) : null].filter(Boolean).join(' · ')}</PrintMark>
      ) : null}
    </div>
  )
}

/** The clinic's name, header lines, address and contact numbers, from the server's print settings. */
export function PrintHead({ header, clinicType, onLogoSettled }: { header: PrintHeaderData; clinicType: string | null; onLogoSettled?: () => void }) {
  const contact = [header.phone ? `Phone ${header.phone}` : null, header.email, header.gstin ? `GSTIN ${header.gstin}` : null, header.drug_licence_numbers ? `Drug licence ${header.drug_licence_numbers}` : null]
    .filter(Boolean)
    .join(' · ')
  return (
    <SheetHeader>
      {header.logo_url ? <img src={header.logo_url} alt="Clinic logo" onLoad={onLogoSettled} onError={onLogoSettled} className="max-h-14 w-auto self-start" /> : null}
      <b>{header.name}</b>
      {clinicType ? <span>{clinicType}</span> : null}
      {header.header_lines.map((line) => (
        <span key={line}>{line}</span>
      ))}
      {header.address ? <span>{header.address}</span> : null}
      {contact ? <Hint>{contact}</Hint> : null}
    </SheetHeader>
  )
}

/** The title of the print and, on an edited bill, the day it was edited. */
export function PrintTitle({ title, editedOn }: { title: string; editedOn?: string | null }) {
  return (
    <div className="mt-3 flex flex-col items-center gap-0.5">
      <h2 className="m-0">{title}</h2>
      {editedOn ? <Hint>{`Edited on ${formatDate(editedOn)}`}</Hint> : null}
    </div>
  )
}

/** Declaration and terms, who billed, settled and prepared it (or the ``people`` a receipt or a refund note
 *  names instead), and the computer-generated line. */
export function PrintFooterBlock({ footer, people: named }: { footer: PrintFooter; people?: [string, Stamp | undefined][] }) {
  const people: [string, Stamp | undefined][] = named ?? [
    ['Billed by', footer.billed_by],
    ['Settled by', footer.settled_by],
    ['Prepared by', footer.prepared_by],
  ]
  const shown = people.filter(([, stamp]) => stamp)
  return (
    <footer aria-label="Footer" className="mt-4 flex flex-col gap-2">
      {footer.declaration ? <p className="m-0 whitespace-pre-line">{footer.declaration}</p> : null}
      {footer.terms ? <p className="m-0 whitespace-pre-line">{footer.terms}</p> : null}
      {shown.length > 0 ? (
        <DetailList>
          {shown.map(([label, stamp]) => (
            <Detail key={label} label={label}>
              {stampText(stamp)}
            </Detail>
          ))}
        </DetailList>
      ) : null}
      <Hint>{footer.computer_generated}</Hint>
    </footer>
  )
}

/** A titled block that screen readers find by its name, in the layout of the print. */
export function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="mt-3 flex flex-col gap-2">
      <h3>{title}</h3>
      {children}
    </section>
  )
}

/** What was paid on this bill: its stored status, each payment's amount applied to this bill (not the payment's
 *  whole amount), refunds, what was received and the balance due (§10.1.1 Payment, §10.1.2 Added). */
export function PaymentFacts({ pay }: { pay: PaymentBlock }) {
  return (
    <AmountList>
      <AmountRow label="Payment">{STATUS_TEXT[pay.status] ?? pay.status}</AmountRow>
      {pay.payments.map((x) => (
        <AmountRow key={x.allocation_id} label={`${x.receipt_number} · ${formatDate(x.date)}`}>
          {x.whole ? x.modes.map((m) => `${m.mode} ${money(m.amount)}`).join(', ') : `${x.modes.map((m) => m.mode).join(', ')} ${money(x.applied)}`}
        </AmountRow>
      ))}
      {pay.refunds.map((r) => (
        <AmountRow key={r.refund_number} label={`Refund ${r.refund_number} · ${formatDate(r.date)}`}>
          {`${r.mode} ${money(r.amount)}`}
        </AmountRow>
      ))}
      <AmountRow label="Received">{money(pay.received)}</AmountRow>
      <AmountRow label="Balance due">{money(pay.balance_due)}</AmountRow>
    </AmountList>
  )
}
