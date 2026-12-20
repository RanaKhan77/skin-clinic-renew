import { useParams, useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { DataTable } from '../../components/ui/DataTable'
import { Detail, DetailList } from '../../components/ui/Detail'
import { Hint, PageHeader } from '../../components/ui/Misc'
import { PrintSheet, SheetHeader, SheetSection } from '../../components/ui/PrintSheet'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { formatDate } from '../../lib/format'
import { errorText, followUpText, numberText, useCaseSheet, type CaseSheet } from './consultationsApi'

// The case sheet with prescription (PRD #78 req. 12; REQ-PRT-001, §10.1.6): an A4 sheet shown on screen and printed
// through the browser, built with the shared print component like the OP slip. F-11's PDF engine replaces it later. The
// header and the paper size come from the server's print settings; what is on the sheet is one submitted version.

export function CaseSheetPage() {
  const id = Number(useParams().consultationId)
  const [query] = useSearchParams()
  const requested = query.get('version')
  const sheet = useCaseSheet(id, requested !== null && /^\d+$/.test(requested) ? Number(requested) : null)
  if (sheet.isPending) return <LoadingState label="Loading the case sheet…" />
  if (sheet.isError) return <ErrorState title="The case sheet could not be shown" message={errorText(sheet.error)} onRetry={() => void sheet.refetch()} />
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title="Case sheet"
        description={`${sheet.data.patient.full_name} · version ${sheet.data.number}`}
        actions={
          <Button variant="primary" icon="file" onClick={() => window.print()}>
            Print
          </Button>
        }
      />
      <CaseSheetView sheet={sheet.data} />
    </div>
  )
}

const join = (parts: (string | null | undefined)[], by = ' · ') => parts.filter(Boolean).join(by)

/** The §10.1.6 case sheet: patient block, clinical block, medicines table, the added fields and the footer. */
export function CaseSheetView({ sheet }: { sheet: CaseSheet }) {
  const h = sheet.header
  const p = sheet.patient
  const contact = join([h.phone ? `Phone ${h.phone}` : null, h.email, h.gstin ? `GSTIN ${h.gstin}` : null, h.drug_licence_numbers ? `Drug licence ${h.drug_licence_numbers}` : null])
  return (
    <PrintSheet label="Case sheet" paper={sheet.paper_size} pageNumbers>
      <SheetHeader>
        <b>{h.name}</b>
        {h.header_lines.map((line) => (
          <span key={line}>{line}</span>
        ))}
        {h.address ? <span>{h.address}</span> : null}
        {contact ? <Hint>{contact}</Hint> : null}
      </SheetHeader>
      <section aria-label="Patient" className="mt-3 flex flex-col gap-2">
        <h3>Patient</h3>
        <DetailList>
          <Detail label="Name">{join([p.title, p.full_name], ' ')}</Detail>
          <Detail label="Patient ID">{p.patient_number}</Detail>
          <Detail label="Age and sex">{join([p.age === null ? null : `${p.age} years`, p.gender])}</Detail>
          <Detail label="Phone">{p.mobile}</Detail>
          <Detail label="Address" wide>
            {p.address}
          </Detail>
          <Detail label="Date">{formatDate(sheet.consulted_on)}</Detail>
          <Detail label="Doctor">{sheet.doctor.name}</Detail>
        </DetailList>
      </section>
      <section aria-label="Clinical" className="mt-3 flex flex-col gap-2">
        <h3>Clinical</h3>
        <ClinicalBlock sheet={sheet} />
      </section>
      <SheetSection title="Medicines">
        {sheet.medicines.length === 0 ? (
          <Hint>No medicines prescribed.</Hint>
        ) : (
          <DataTable
            label="Medicines"
            rows={sheet.medicines.map((m, i) => ({ ...m, n: i }))}
            rowKey={(m) => m.n}
            columns={[
              { key: 'item', header: 'Item', cell: (m) => m.medicine },
              { key: 'unit', header: 'Unit', cell: (m) => m.unit },
              { key: 'dosage', header: 'Dosage', cell: (m) => m.dosage },
              { key: 'days', header: 'Days', cell: (m) => m.days },
              { key: 'remarks', header: 'Remarks', cell: (m) => m.remarks },
            ]}
          />
        )}
        {sheet.prescription_text ? <p className="m-0 whitespace-pre-line">{sheet.prescription_text}</p> : null}
      </SheetSection>
      <section aria-label="Further details" className="mt-3 flex flex-col gap-2">
        <DetailList>
          <Detail label="Treatment journeys">{sheet.journeys.filter(Boolean).join(', ')}</Detail>
          <Detail label="Doctor's registration number">{sheet.doctor.registration_number}</Detail>
          {sheet.allergies ? <Detail label="Allergies">{sheet.allergies}</Detail> : null}
        </DetailList>
      </section>
      <footer className="mt-6 flex flex-wrap items-end justify-between gap-4">
        <span>Consultant signature</span>
        <b>{sheet.footer.consultant}</b>
      </footer>
    </PrintSheet>
  )
}

/** Findings, treatment and procedures, investigations and the next follow-up, as the sheet prints them. */
function ClinicalBlock({ sheet }: { sheet: CaseSheet }) {
  const k = sheet.clinical
  const vitals = k.vitals.map((v) => `${v.label ?? 'Clinical field'}${v.unit ? ` (${v.unit})` : ''}: ${v.value_number !== null ? numberText(v.value_number) : (v.value_text ?? '')}`)
  const procedures = k.procedures.map((p) =>
    join([p.procedure, p.instructions, p.planned_sessions ? `${p.planned_sessions} ${p.planned_sessions === 1 ? 'session' : 'sessions'}` : null, p.planned_on ? `planned ${formatDate(p.planned_on)}` : null]),
  )
  return (
    <DetailList>
      <Detail label="Complaints" wide>
        {k.complaints}
      </Detail>
      <Detail label="Findings" wide>
        {k.findings}
      </Detail>
      <Detail label="Vitals" wide>
        {vitals.join(' · ')}
      </Detail>
      <Detail label="Diagnosis" wide>
        {k.diagnoses.map((d) => join([d.keyword, d.text])).join(', ')}
      </Detail>
      <Detail label="Treatment and procedures" wide>
        {[k.treatment_advised, ...procedures].filter(Boolean).join('\n')}
      </Detail>
      <Detail label="Investigations" wide>
        {k.investigations.map((i) => join([i.investigation, i.remarks])).join(', ')}
      </Detail>
      <Detail label="Next follow-up" wide>
        {k.follow_up ? followUpText(k.follow_up, formatDate) : null}
      </Detail>
    </DetailList>
  )
}
