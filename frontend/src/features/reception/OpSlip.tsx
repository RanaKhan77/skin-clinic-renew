import { useState } from 'react'
import { useNavigate } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { AmountList, AmountRow, Detail, DetailList } from '../../components/ui/Detail'
import { Hint, Note } from '../../components/ui/Misc'
import { PrintSheet, SheetHeader, SheetSection } from '../../components/ui/PrintSheet'
import { useAuth } from '../../lib/authContext'
import { formatDate, formatTime } from '../../lib/format'
import { errorText } from '../billing/billingApi'
import { useWrite } from '../billing/useWrite'
import { money } from '../masters/mastersApi'
import { chargeNote, type Slip } from './receptionApi'

// The simple OP slip (PRD #44 req. 8): shown on screen and printed through the browser. F-11's PDF
// print engine replaces it later. The header and the paper size come from the server's print
// settings; the amounts are the charges due stored on the visit.

export function OpSlipDialog({ slip, onClose }: { slip: Slip; onClose: () => void }) {
  const { can } = useAuth()
  const navigate = useNavigate()
  const write = useWrite()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // F-11: a visit with charges due is billed from here; the slip stays for a visit with nothing to bill.
  const billable = can('billing.create') && (/[1-9]/.test(slip.registration_fee_due) || /[1-9]/.test(slip.consultation_fee_due))
  const createBill = async () => {
    setBusy(true)
    setError(null)
    try {
      const out = await write.send<{ id: number }>('POST', '/billing/bills/consultation', { visit_id: slip.visit_id })
      void navigate(`/reception/billing/bills/${out.id}`)
    } catch (err) {
      setError(errorText(err))
      setBusy(false)
    }
  }
  return (
    <Dialog
      title="OP slip"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Done</Button>
          {billable ? (
            <Button busy={busy} onClick={() => void createBill()}>
              Create consultation bill
            </Button>
          ) : null}
          <Button variant="primary" icon="file" onClick={() => window.print()}>
            Print
          </Button>
        </>
      }
    >
      {error ? <Note tone="error">{error}</Note> : null}
      <OpSlip slip={slip} />
    </Dialog>
  )
}

export function OpSlip({ slip }: { slip: Slip }) {
  const h = slip.header
  const contact = [h.phone ? `Phone ${h.phone}` : null, h.email, h.gstin ? `GSTIN ${h.gstin}` : null, h.drug_licence_numbers ? `Drug licence ${h.drug_licence_numbers}` : null]
    .filter(Boolean)
    .join(' · ')
  return (
    <PrintSheet label="OP slip" paper={slip.paper_size}>
      <SheetHeader>
        <b>{h.name}</b>
        {h.header_lines.map((line) => (
          <span key={line}>{line}</span>
        ))}
        {h.address ? <span>{h.address}</span> : null}
        {contact ? <Hint>{contact}</Hint> : null}
      </SheetHeader>
      <SheetSection title="OP slip">
        <DetailList>
          <Detail label="Patient">{[slip.title, slip.full_name].filter(Boolean).join(' ')}</Detail>
          <Detail label="Patient number">{slip.patient_number}</Detail>
          <Detail label="Age and gender">{[slip.age === null ? null : `${slip.age} years`, slip.gender].filter(Boolean).join(' · ')}</Detail>
          <Detail label="Mobile">{slip.mobile}</Detail>
          <Detail label="OP number">
            <b>{slip.visit_number}</b>
          </Detail>
          <Detail label="Date">{`${formatDate(slip.visit_date)} · ${formatTime(slip.visit_time)}`}</Detail>
          <Detail label="Doctor">{slip.doctor}</Detail>
          <Detail label="Department">{slip.department}</Detail>
          <Detail label="Visit type">{slip.visit_type}</Detail>
        </DetailList>
      </SheetSection>
      <SheetSection title="Charges due">
        <AmountList>
          <AmountRow label="Registration fee" note={chargeNote(slip.registration_fee_note)}>
            {money(slip.registration_fee_due)}
          </AmountRow>
          <AmountRow label="Consultation charge" note={chargeNote(slip.consultation_fee_note)}>
            {money(slip.consultation_fee_due)}
          </AmountRow>
        </AmountList>
      </SheetSection>
    </PrintSheet>
  )
}
