import { useState, type ReactNode } from 'react'
import { Button } from '../../components/ui/Button'
import { Panel } from '../../components/ui/Card'
import { ChipGroup } from '../../components/ui/ChipGroup'
import { Badge, Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextArea, TextField } from '../../components/ui/TextField'
import { actedText, INTERVAL_UNITS, type FollowUpKind, type LinkedJourney, type Medicine, type Options } from './consultationsApi'
import { newKey, type DiagnosisRow, type FollowUpDraft, type InvestigationRow, type LineRow, type ProcedureRow, type VitalField } from './draft'

// The sections of the consultation form (PRD #78 req. 4 to 9; tech spec Screens). They hold no state of their own beyond
// what a person is typing into an "add" row; the draft and the refusals are the editor's.

/** What the sections need to know about the journeys: which are linked, and whether items name one. */
export type JourneyInfo = { on: boolean; links: LinkedJourney[] }
type Rows = Record<string, string>
const many = (j: JourneyInfo) => j.on && j.links.length > 1

/** A titled part of the form, named for screen readers and keyboard users. */
export function Part({ title, children, error }: { title: string; children: ReactNode; error?: string }) {
  return (
    <section aria-label={title} className="flex flex-col gap-2.5">
      <h3>{title}</h3>
      {children}
      {error ? <Note tone="error">{error}</Note> : null}
    </section>
  )
}

/** One entered item: its name, its fields, and the refusal the server gave for it. */
function Row({ name, error, children, actions }: { name: string; error?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <li aria-label={name}>
      <Panel>
        <div className="flex flex-col gap-2.5 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <b>{name}</b>
            {actions}
          </div>
          <div className="grid items-end gap-3 md:grid-cols-4">{children}</div>
          {error ? <Note tone="error">{error}</Note> : null}
        </div>
      </Panel>
    </li>
  )
}

function JourneyChoice({ name, journeys, value, disabled, onChange }: { name: string; journeys: JourneyInfo; value: string; disabled?: boolean; onChange: (value: string) => void }) {
  if (!many(journeys)) return null
  return (
    <Select
      label={`Journey for ${name}`}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      options={[{ value: '', label: 'Choose the journey' }, ...journeys.links.map((j) => ({ value: String(j.journey_id), label: j.label ?? 'Journey' }))]}
    />
  )
}

const remove = (label: string, onClick: () => void) => (
  <Button size="sm" variant="danger" onClick={onClick}>
    {label}
  </Button>
)

// --- Vitals --------------------------------------------------------------------------------------------------------------

export function VitalsPart({ fields, values, errors, onChange }: { fields: VitalField[]; values: Record<number, string>; errors: Rows; onChange: (id: number, value: string) => void }) {
  if (fields.length === 0) return null
  return (
    <Part title="Vitals">
      <div className="grid gap-3 md:grid-cols-4">
        {fields.map((f) => (
          <TextField
            key={f.id}
            label={`${f.label}${f.unit ? ` (${f.unit})` : ''}${f.inactive ? ' (inactive)' : ''}`}
            required={f.required}
            type={f.type === 'number' ? 'number' : 'text'}
            step={f.type === 'number' ? 'any' : undefined}
            value={values[f.id] ?? ''}
            error={errors[`vitals.${f.id}`]}
            onChange={(e) => onChange(f.id, e.target.value)}
          />
        ))}
      </div>
    </Part>
  )
}

// --- Diagnosis -----------------------------------------------------------------------------------------------------------

export function DiagnosisPart({
  rows, keywords, journeys, rowErrors, keywordError, onChange, onAddKeyword, onAddText,
}: {
  rows: DiagnosisRow[]
  keywords: Options['diagnosis_keywords']
  journeys: JourneyInfo
  rowErrors: Rows
  /** The refusal of the inline add, shown on its field. */
  keywordError?: string
  onChange: (rows: DiagnosisRow[]) => void
  /** Adds a keyword typed here to the master and selects it; resolves with the refusal's text, or null when it worked. */
  onAddKeyword: (name: string) => Promise<string | null>
  onAddText: (text: string) => void
}) {
  const [typed, setTyped] = useState('')
  const [free, setFree] = useState('')
  const [busy, setBusy] = useState(false)
  const listed = new Set(keywords.map((k) => k.id))
  const options = [
    ...keywords.map((k) => ({ id: k.id, label: k.name })),
    ...rows.filter((r) => r.keywordId !== null && !listed.has(r.keywordId)).map((r) => ({ id: r.keywordId!, label: r.name, inactive: true })),
  ]
  const only = journeys.on && journeys.links.length === 1 ? String(journeys.links[0]!.journey_id) : ''
  const chosen = rows.flatMap((r) => (r.keywordId === null ? [] : [r.keywordId]))
  const toggle = (ids: number[]) => {
    const kept = rows.filter((r) => r.keywordId === null || ids.includes(r.keywordId))
    const added = ids
      .filter((id) => !chosen.includes(id))
      .map((id): DiagnosisRow => ({ key: newKey(), id: null, journey: only, keywordId: id, name: options.find((o) => o.id === id)?.label ?? '', text: '' }))
    onChange([...kept, ...added])
  }
  const patch = (key: string, part: Partial<DiagnosisRow>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...part } : r)))
  return (
    <Part title="Diagnosis">
      <ChipGroup label="Diagnosis" options={options} selected={chosen} onChange={toggle} />
      <div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <TextField label="New diagnosis keyword" hint="Not in the list? Type and add; every doctor can then choose it." value={typed} error={keywordError} onChange={(e) => setTyped(e.target.value)} />
        <Button
          busy={busy}
          onClick={() => {
            if (typed.trim() === '') return
            setBusy(true)
            void onAddKeyword(typed.trim()).then((refusal) => {
              setBusy(false)
              if (refusal === null) setTyped('')
            })
          }}
        >
          Add keyword
        </Button>
      </div>
      <div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <TextField label="Free-text diagnosis" value={free} onChange={(e) => setFree(e.target.value)} />
        <Button
          onClick={() => {
            if (free.trim() === '') return
            onAddText(free.trim())
            setFree('')
          }}
        >
          Add free text
        </Button>
      </div>
      {rows.length > 0 ? (
        <ul aria-label="Diagnoses" className="m-0 flex list-none flex-col gap-2 p-0">
          {rows.map((r) => {
            const name = r.name || r.text
            return (
              <Row key={r.key} name={name} error={rowErrors[r.key]} actions={remove(`Remove diagnosis ${name}`, () => onChange(rows.filter((x) => x.key !== r.key)))}>
                <JourneyChoice name={name} journeys={journeys} value={r.journey} onChange={(journey) => patch(r.key, { journey })} />
              </Row>
            )
          })}
        </ul>
      ) : null}
    </Part>
  )
}

// --- Procedures ----------------------------------------------------------------------------------------------------------

export function ProceduresPart({
  rows, procedures, journeys, rowErrors, onChange,
}: {
  rows: ProcedureRow[]
  procedures: Options['procedures']
  journeys: JourneyInfo
  rowErrors: Rows
  onChange: (rows: ProcedureRow[]) => void
}) {
  const [picked, setPicked] = useState('')
  const only = journeys.on && journeys.links.length === 1 ? String(journeys.links[0]!.journey_id) : ''
  const patch = (key: string, part: Partial<ProcedureRow>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...part } : r)))
  const add = () => {
    const found = procedures.find((p) => String(p.id) === picked)
    if (!found) return
    onChange([
      ...rows,
      { key: newKey(), id: null, journey: only, procedureId: found.id, name: found.name, instructions: '', sessions: found.default_sessions === null ? '' : String(found.default_sessions), plannedOn: '', plannedTime: '', acted: null },
    ])
    setPicked('')
  }
  return (
    <Part title="Recommend procedures">
      <div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <Select label="Procedure" value={picked} onChange={(e) => setPicked(e.target.value)} options={[{ value: '', label: 'Choose the procedure' }, ...procedures.map((p) => ({ value: String(p.id), label: p.name }))]} />
        <Button onClick={add}>Add procedure</Button>
      </div>
      {rows.length > 0 ? (
        <ul aria-label="Recommended procedures" className="m-0 flex list-none flex-col gap-2 p-0">
          {rows.map((r) => (
            <Row
              key={r.key}
              name={r.name}
              error={rowErrors[r.key]}
              actions={
                r.acted !== null ? <Badge tone="blue">{actedText(r.acted) ?? 'Acted on'}</Badge> : remove(`Remove ${r.name}`, () => onChange(rows.filter((x) => x.key !== r.key)))
              }
            >
              <TextField label={`Instructions for ${r.name}`} className="md:col-span-2" value={r.instructions} onChange={(e) => patch(r.key, { instructions: e.target.value })} />
              <TextField label={`Sessions for ${r.name}`} type="number" min={1} value={r.sessions} disabled={r.acted !== null} onChange={(e) => patch(r.key, { sessions: e.target.value })} />
              <TextField label={`Planned date for ${r.name}`} type="date" value={r.plannedOn} disabled={r.acted !== null} onChange={(e) => patch(r.key, { plannedOn: e.target.value })} />
              <TextField label={`Planned time for ${r.name}`} type="time" value={r.plannedTime} disabled={r.acted !== null} onChange={(e) => patch(r.key, { plannedTime: e.target.value })} />
              <JourneyChoice name={r.name} journeys={journeys} value={r.journey} disabled={r.acted !== null} onChange={(journey) => patch(r.key, { journey })} />
            </Row>
          ))}
        </ul>
      ) : null}
    </Part>
  )
}

// --- Prescription --------------------------------------------------------------------------------------------------------

export function PrescriptionPart({
  rows, text, units, journeys, rowErrors, error, search, onChange, onText,
}: {
  rows: LineRow[]
  text: string
  units: Options['units']
  journeys: JourneyInfo
  rowErrors: Rows
  error?: string
  /** The medicine search (a POST with the text in the body); resolves with the medicines found, or the refusal text. */
  search: (q: string) => Promise<Medicine[] | string>
  onChange: (rows: LineRow[]) => void
  onText: (text: string) => void
}) {
  const [q, setQ] = useState('')
  const [found, setFound] = useState<Medicine[] | null>(null)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const only = journeys.on && journeys.links.length === 1 ? String(journeys.links[0]!.journey_id) : ''
  const patch = (key: string, part: Partial<LineRow>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...part } : r)))
  const run = () => {
    setBusy(true)
    setSearchError(null)
    void search(q.trim()).then((result) => {
      setBusy(false)
      if (typeof result === 'string') {
        setSearchError(result)
        setFound(null)
      } else setFound(result)
    })
  }
  const add = (m: Medicine) => {
    onChange([
      ...rows,
      { key: newKey(), id: null, journey: only, medicineId: m.id, name: m.name, unitId: m.unit_id === null ? '' : String(m.unit_id), dosage: m.dosage ?? '', days: m.days === null ? '' : String(m.days), remarks: '', acted: null },
    ])
    setFound(null)
    setQ('')
  }
  return (
    <Part title="Prescription" error={error}>
      <div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <TextField
          label="Search medicine"
          value={q}
          error={searchError ?? undefined}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              run()
            }
          }}
        />
        <Button busy={busy} onClick={run}>
          Search
        </Button>
      </div>
      {found !== null ? (
        found.length === 0 ? (
          <Hint>No medicine found.</Hint>
        ) : (
          <ul aria-label="Medicines found" className="m-0 flex list-none flex-wrap gap-2 p-0">
            {found.map((m) => (
              <li key={m.id}>
                <Button size="sm" onClick={() => add(m)}>{`Add ${m.name}`}</Button>
              </li>
            ))}
          </ul>
        )
      ) : null}
      {rows.length > 0 ? (
        <ul aria-label="Prescription lines" className="m-0 flex list-none flex-col gap-2 p-0">
          {rows.map((r) => {
            const known = r.unitId === '' || units.some((u) => String(u.id) === r.unitId)
            return (
              <Row
                key={r.key}
                name={r.name}
                error={rowErrors[r.key]}
                actions={r.acted !== null ? <Badge tone="blue">{actedText(r.acted) ?? 'Acted on'}</Badge> : remove(`Remove ${r.name}`, () => onChange(rows.filter((x) => x.key !== r.key)))}
              >
                <Select
                  label={`Unit for ${r.name}`}
                  value={r.unitId}
                  disabled={r.acted !== null}
                  onChange={(e) => patch(r.key, { unitId: e.target.value })}
                  options={[{ value: '', label: 'No unit' }, ...(known ? [] : [{ value: r.unitId, label: 'Unit (inactive)' }]), ...units.map((u) => ({ value: String(u.id), label: u.name }))]}
                />
                <TextField label={`Dosage for ${r.name}`} value={r.dosage} onChange={(e) => patch(r.key, { dosage: e.target.value })} />
                <TextField label={`Days for ${r.name}`} type="number" min={1} value={r.days} disabled={r.acted !== null} onChange={(e) => patch(r.key, { days: e.target.value })} />
                <TextField label={`Remarks for ${r.name}`} value={r.remarks} onChange={(e) => patch(r.key, { remarks: e.target.value })} />
                <JourneyChoice name={r.name} journeys={journeys} value={r.journey} disabled={r.acted !== null} onChange={(journey) => patch(r.key, { journey })} />
              </Row>
            )
          })}
        </ul>
      ) : null}
      <TextArea label="Prescription text" rows={2} value={text} onChange={(e) => onText(e.target.value)} />
    </Part>
  )
}

// --- Investigations ------------------------------------------------------------------------------------------------------

export function InvestigationsPart({
  rows, investigations, journeys, rowErrors, onChange,
}: {
  rows: InvestigationRow[]
  investigations: Options['investigations']
  journeys: JourneyInfo
  rowErrors: Rows
  onChange: (rows: InvestigationRow[]) => void
}) {
  const only = journeys.on && journeys.links.length === 1 ? String(journeys.links[0]!.journey_id) : ''
  const listed = new Set(investigations.map((i) => i.id))
  const options = [
    ...investigations.map((i) => ({ id: i.id, label: i.name })),
    ...rows.filter((r) => !listed.has(r.investigationId)).map((r) => ({ id: r.investigationId, label: r.name, inactive: true })),
  ]
  const chosen = rows.map((r) => r.investigationId)
  const toggle = (ids: number[]) => {
    const kept = rows.filter((r) => ids.includes(r.investigationId))
    const added = ids
      .filter((id) => !chosen.includes(id))
      .map((id): InvestigationRow => ({ key: newKey(), id: null, journey: only, investigationId: id, name: options.find((o) => o.id === id)?.label ?? '', remarks: '' }))
    onChange([...kept, ...added])
  }
  const patch = (key: string, part: Partial<InvestigationRow>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...part } : r)))
  return (
    <Part title="Investigations">
      <ChipGroup label="Investigations" options={options} selected={chosen} onChange={toggle} hint="Tests done at an outside lab." />
      {rows.length > 0 ? (
        <ul aria-label="Investigations advised" className="m-0 flex list-none flex-col gap-2 p-0">
          {rows.map((r) => (
            <Row key={r.key} name={r.name} error={rowErrors[r.key]}>
              <TextField label={`Remarks for ${r.name}`} className="md:col-span-2" value={r.remarks} onChange={(e) => patch(r.key, { remarks: e.target.value })} />
              <JourneyChoice name={r.name} journeys={journeys} value={r.journey} onChange={(journey) => patch(r.key, { journey })} />
            </Row>
          ))}
        </ul>
      ) : null}
    </Part>
  )
}

// --- Follow-up, allergies and the desk note ---------------------------------------------------------------------------------

const KIND_LABEL: Record<FollowUpKind, string> = { date: 'On a date', interval: 'After an interval', not_required: 'Not required' }

export function FollowUpPart({
  value, journeys, allergies, billing, errors, onChange, onAllergies, onBilling,
}: {
  value: FollowUpDraft
  journeys: JourneyInfo
  allergies: string
  billing: string
  errors: Rows
  onChange: (value: FollowUpDraft) => void
  onAllergies: (text: string) => void
  onBilling: (text: string) => void
}) {
  const set = (part: Partial<FollowUpDraft>) => onChange({ ...value, ...part })
  return (
    <Part title="Follow-up and desk note">
      <div className="grid items-end gap-3 md:grid-cols-4">
        <Select
          label="Follow-up"
          value={value.kind}
          error={errors.follow_up}
          onChange={(e) => set({ kind: e.target.value as FollowUpDraft['kind'] })}
          options={[{ value: '', label: 'Choose…' }, ...(['date', 'interval', 'not_required'] as const).map((k) => ({ value: k, label: KIND_LABEL[k] }))]}
        />
        {value.kind === 'date' ? <TextField label="Follow-up date" type="date" value={value.dueOn} onChange={(e) => set({ dueOn: e.target.value })} /> : null}
        {value.kind === 'interval' ? (
          <>
            <TextField label="Interval" type="number" min={1} value={value.count} onChange={(e) => set({ count: e.target.value })} />
            <Select label="Interval unit" value={value.unit} onChange={(e) => set({ unit: e.target.value as FollowUpDraft['unit'] })} options={INTERVAL_UNITS.map((u) => ({ value: u.value, label: u.label }))} />
          </>
        ) : null}
        {value.kind === 'date' || value.kind === 'interval' ? <JourneyChoice name="follow-up" journeys={journeys} value={value.journey} onChange={(journey) => set({ journey })} /> : null}
      </div>
      <TextArea label="Allergies" rows={2} value={allergies} error={errors.allergies} onChange={(e) => onAllergies(e.target.value)} />
      <TextField label="Note for the desk (billing)" value={billing} error={errors.billing_comment} onChange={(e) => onBilling(e.target.value)} />
    </Part>
  )
}
