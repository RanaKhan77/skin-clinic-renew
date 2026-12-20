// The editable draft of a consultation as the form holds it, and the whole-draft save body built from it (PRD #78 req. 4,
// 6 to 9; backend consultations/schemas.py SaveIn). Pure functions: the server checks every rule again.
import type { Content, FollowUpKind, Options } from './consultationsApi'
import { numberText, timeValue } from './consultationsApi'

let counter = 0
/** A key for a row that is not on the server yet. */
export const newKey = (): string => `n${++counter}`

type Base = { key: string; id: number | null; /** The journey's id as text; empty: not chosen. */ journey: string }
export type DiagnosisRow = Base & { keywordId: number | null; name: string; text: string }
export type ProcedureRow = Base & {
  procedureId: number
  name: string
  instructions: string
  sessions: string
  plannedOn: string
  plannedTime: string
  /** What a later feature did with it (confirmed, dispensed): it cannot be removed or have its identity changed. */
  acted: string | null
}
export type LineRow = Base & { medicineId: number; name: string; unitId: string; dosage: string; days: string; remarks: string; acted: string | null }
export type InvestigationRow = Base & { investigationId: number; name: string; remarks: string }
export type FollowUpDraft = { kind: '' | FollowUpKind; dueOn: string; count: string; unit: 'days' | 'weeks' | 'months'; journey: string }

export type Draft = {
  /** The value of each clinical field by id, as typed. */
  vitals: Record<number, string>
  diagnoses: DiagnosisRow[]
  procedures: ProcedureRow[]
  lines: LineRow[]
  prescriptionText: string
  investigations: InvestigationRow[]
  followUp: FollowUpDraft
  billing: string
  allergies: string
}

const journeyText = (id: number | null) => (id === null ? '' : String(id))

/** A clinical field as the form shows it: from the master, or a value already recorded for a field no longer in use. */
export type VitalField = { id: number; label: string; unit: string | null; type: 'number' | 'text'; required: boolean; inactive: boolean }
export function vitalFields(options: Options, content: Content): VitalField[] {
  const fields: VitalField[] = options.clinical_fields.map((f) => ({ id: f.id, label: f.label, unit: f.unit, type: f.field_type, required: f.required, inactive: false }))
  for (const v of content.vitals) {
    if (!fields.some((f) => f.id === v.clinical_field_id)) {
      fields.push({ id: v.clinical_field_id, label: v.label ?? 'Clinical field', unit: v.unit, type: v.value_number !== null ? 'number' : 'text', required: false, inactive: true })
    }
  }
  return fields
}

export function draftFrom(content: Content, allergies: string | null = content.allergies): Draft {
  const vitals: Record<number, string> = {}
  for (const v of content.vitals) vitals[v.clinical_field_id] = v.value_number !== null ? numberText(v.value_number) : (v.value_text ?? '')
  const follow = content.follow_up
  return {
    vitals,
    diagnoses: content.diagnoses.map((d) => ({ key: `i${d.id}`, id: d.id, journey: journeyText(d.journey_id), keywordId: d.diagnosis_keyword_id, name: d.keyword ?? '', text: d.text ?? '' })),
    procedures: content.procedures.map((p) => ({
      key: `i${p.id}`, id: p.id, journey: journeyText(p.journey_id), procedureId: p.procedure_master_id, name: p.procedure ?? 'Procedure', instructions: p.instructions ?? '',
      sessions: p.planned_sessions === null ? '' : String(p.planned_sessions), plannedOn: p.planned_on ?? '', plannedTime: timeValue(p.planned_time),
      acted: p.acted_on_at === null ? null : (p.acted_on_kind ?? 'acted'),
    })),
    lines: (content.prescription?.lines ?? []).map((l) => ({
      key: `i${l.id}`, id: l.id, journey: journeyText(l.journey_id), medicineId: l.medicine_id, name: l.medicine ?? 'Medicine', unitId: l.unit_id === null ? '' : String(l.unit_id),
      dosage: l.dosage ?? '', days: l.days === null ? '' : String(l.days), remarks: l.remarks ?? '', acted: l.acted_on_at === null ? null : (l.acted_on_kind ?? 'acted'),
    })),
    prescriptionText: content.prescription?.text ?? '',
    investigations: content.investigations.map((i) => ({ key: `i${i.id}`, id: i.id, journey: journeyText(i.journey_id), investigationId: i.investigation_id, name: i.investigation ?? 'Investigation', remarks: i.remarks ?? '' })),
    followUp: {
      kind: follow?.kind ?? '',
      dueOn: follow?.kind === 'date' ? (follow.due_on ?? '') : '',
      count: follow?.kind === 'interval' && follow.interval_count !== null ? String(follow.interval_count) : '',
      unit: follow?.interval_unit ?? 'weeks',
      journey: journeyText(follow?.journey_id ?? null),
    },
    billing: content.billing_comment ?? '',
    allergies: allergies ?? '',
  }
}

const orNull = (text: string): string | null => (text.trim() === '' ? null : text.trim())
const numberOrNull = (text: string): number | null => (text.trim() === '' ? null : Number(text))

/** Where each sent row sits in the request, so a refusal that names a position can be shown on its row. */
export type Sent = { vitals: number[]; diagnoses: string[]; procedures: string[]; lines: string[]; investigations: string[] }

export function saveBody(
  draft: Draft,
  ctx: { version: number; journeysOn: boolean; links: number[]; fields: VitalField[] },
): { body: Record<string, unknown>; sent: Sent } {
  // With one linked journey an item without a choice belongs to it; with several the doctor chooses (decision 7, D-33).
  const sole = ctx.links.length === 1 ? ctx.links[0]! : null
  const journeyOf = (text: string): number | null => (!ctx.journeysOn ? null : text !== '' ? Number(text) : sole)
  const withId = (id: number | null) => (id === null ? {} : { id })
  const vitals: Record<string, unknown>[] = []
  const sentVitals: number[] = []
  for (const f of ctx.fields) {
    const text = (draft.vitals[f.id] ?? '').trim()
    if (text === '') continue
    vitals.push(f.type === 'number' ? { clinical_field_id: f.id, value_number: Number(text) } : { clinical_field_id: f.id, value_text: text })
    sentVitals.push(f.id)
  }
  const follow = draft.followUp
  const followUp =
    follow.kind === ''
      ? null
      : follow.kind === 'not_required'
        ? { kind: follow.kind, due_on: null, interval_count: null, interval_unit: null, journey_id: null }
        : {
            kind: follow.kind,
            due_on: follow.kind === 'date' ? orNull(follow.dueOn) : null,
            interval_count: follow.kind === 'interval' ? numberOrNull(follow.count) : null,
            interval_unit: follow.kind === 'interval' ? follow.unit : null,
            journey_id: journeyOf(follow.journey),
          }
  return {
    body: {
      version: ctx.version,
      vitals,
      diagnoses: draft.diagnoses.map((d) => ({ ...withId(d.id), diagnosis_keyword_id: d.keywordId, text: orNull(d.text), journey_id: journeyOf(d.journey) })),
      procedures: draft.procedures.map((p) => ({
        ...withId(p.id), procedure_master_id: p.procedureId, instructions: orNull(p.instructions), planned_sessions: numberOrNull(p.sessions),
        planned_on: orNull(p.plannedOn), planned_time: orNull(p.plannedTime), journey_id: journeyOf(p.journey),
      })),
      prescription: {
        text: orNull(draft.prescriptionText),
        lines: draft.lines.map((l) => ({
          ...withId(l.id), medicine_id: l.medicineId, unit_id: numberOrNull(l.unitId), dosage: orNull(l.dosage), days: numberOrNull(l.days), remarks: orNull(l.remarks), journey_id: journeyOf(l.journey),
        })),
      },
      investigations: draft.investigations.map((i) => ({ ...withId(i.id), investigation_id: i.investigationId, remarks: orNull(i.remarks), journey_id: journeyOf(i.journey) })),
      follow_up: followUp,
      billing_comment: orNull(draft.billing),
      allergies: orNull(draft.allergies),
    },
    sent: {
      vitals: sentVitals,
      diagnoses: draft.diagnoses.map((r) => r.key),
      procedures: draft.procedures.map((r) => r.key),
      lines: draft.lines.map((r) => r.key),
      investigations: draft.investigations.map((r) => r.key),
    },
  }
}

/** Where the server's refusal belongs on the form: a row by its key, or a part by its name. */
export type Place = { row: string } | { part: string } | null
export function placeOf(field: string | null, sent: Sent | null): Place {
  if (!field) return null
  const at = /^(vitals|diagnoses|procedures|prescription\.lines|investigations)\.(\d+)\./.exec(field)
  if (at && sent) {
    const position = Number(at[2])
    if (at[1] === 'vitals') {
      const id = sent.vitals[position]
      return id === undefined ? null : { part: `vitals.${id}` }
    }
    const list = at[1] === 'diagnoses' ? sent.diagnoses : at[1] === 'procedures' ? sent.procedures : at[1] === 'investigations' ? sent.investigations : sent.lines
    const key = list[position]
    return key === undefined ? null : { row: key }
  }
  if (/^vitals\.\d+$/.test(field)) return { part: field }
  if (field === 'journeys' || field.startsWith('journey_id')) return { part: 'journeys' }
  if (field.startsWith('follow_up')) return { part: 'follow_up' }
  if (field === 'billing_comment' || field === 'allergies' || field === 'prescription.text') return { part: field }
  return null
}
