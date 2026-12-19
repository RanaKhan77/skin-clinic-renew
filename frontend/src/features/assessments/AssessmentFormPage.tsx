import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { CheckGrid } from '../../components/ui/CheckGrid'
import { Hint, Note, PageHeader } from '../../components/ui/Misc'
import { QuestionField } from '../../components/ui/QuestionField'
import { NO_ANSWER, type AnswerValue } from '../../components/ui/questionTypes'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextArea } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { formatDate } from '../../lib/format'
import { useRequestId } from '../reception/idempotency'
import { usePatientDetails } from '../reception/receptionApi'
import {
  answerValue, errorText, keys, PERMISSION, questionDefinitions, useAssessment, useAssessmentOptions, usePatientAssessments, usePrefill,
  type ApiAnswer, type Content, type Detail, type Options, type TemplateVersion,
} from './assessmentsApi'

// The assessment form (PRD #70 req. 4, 5, 6, 8, 14; REQ-ASM-002, REQ-ASM-008; VR-012 to VR-016): a new assessment on
// today's visit, an Update pre-filled from the last one (?from=), or a doctor's update of a saved one (?update=),
// which saves a new version. The server checks every rule; the screen asks, shows the refusal on the field it names
// and checks only the main reason and the required questions before it asks.

export function AssessmentFormPage() {
  const params = useParams()
  const [query] = useSearchParams()
  const { can } = useAuth()
  const patientId = Number(params.patientId)
  const number = (name: string): number | null => {
    const value = query.get(name)
    return value !== null && /^\d+$/.test(value) ? Number(value) : null
  }
  const update = number('update')
  if (!Number.isInteger(patientId) || patientId < 1) return <Note>There is no such patient.</Note>
  if (query.get('update') !== null) {
    if (!can(PERMISSION.update)) return <Note>You do not have permission to update assessments.</Note>
    return update === null ? <Note>There is no such assessment.</Note> : <UpdateMode patientId={patientId} assessmentId={update} />
  }
  if (!can(PERMISSION.fill)) return <Note>You do not have permission to fill assessments.</Note>
  const visit = number('visit')
  return visit === null ? <Note>Open the form from a visit of the patient.</Note> : <FillMode patientId={patientId} visitId={visit} fromId={number('from')} />
}

function Loading() {
  return <LoadingState label="Loading the form…" />
}

/** A new assessment on today's visit, or an Update pre-filled from the patient's last one. */
function FillMode({ patientId, visitId, fromId }: { patientId: number; visitId: number; fromId: number | null }) {
  const options = useAssessmentOptions()
  const patient = usePatientDetails(patientId)
  const panel = usePatientAssessments(patientId)
  const prefill = usePrefill(fromId ?? 0, fromId !== null)
  // The form is rebuilt only when the person asks to reload it, never by a background refetch (that would drop what was typed).
  const [reloads, setReloads] = useState(0)
  const queries = [options, patient, panel, ...(fromId !== null ? [prefill] : [])]
  const failed = queries.find((q) => q.isError)
  if (failed?.error) return <ErrorState message={errorText(failed.error)} onRetry={() => queries.filter((q) => q.isError).forEach((q) => void q.refetch())} />
  if (queries.some((q) => q.isPending) || !options.data || !patient.data || !panel.data) return <Loading />
  const template = prefill.data?.template ?? options.data.template
  const visit = panel.data.visits.find((v) => v.visit_id === visitId)
  const name = patient.data.full_name
  const head = <PageHeader title={`Initial assessment · ${name}`} description={`${patient.data.patient_number}${patient.data.mobile ? ` · ${patient.data.mobile}` : ''}`} />
  const blocked = (message: ReactNode) => (
    <div className="flex flex-col gap-[18px]">
      {head}
      <Note>{message}</Note>
    </div>
  )
  if (template === null) return blocked('There is no reception intake checklist yet. An administrator creates one in Settings › Checklists.')
  if (!template.ready) return blocked('The intake checklist cannot be filled yet: some choice questions have no options. An administrator adds them in Settings › Checklists.')
  if (!visit) return blocked('This is not an open visit today for the patient. An assessment is filled on today’s visit.')
  if (visit.assessment) {
    return blocked(
      <>
        This visit already has an assessment. <Link to={`/reception/assessments/${visit.assessment.id}`}>View the assessment</Link>
      </>,
    )
  }
  const last = prefill.data?.last
  return (
    <AssessmentEditor
      key={`${template.id}:${template.version}:${reloads}`}
      head={head}
      template={template}
      options={options.data}
      initial={prefill.data?.content ?? null}
      saveLabel="Save assessment"
      path="/assessments"
      extra={{ visit_id: visitId, template_version_id: template.id, template_version: template.version, ...(fromId !== null ? { carried_from_id: fromId } : {}) }}
      side={
        <>
          <p className="m-0">{`Visit ${visit.visit_number}${visit.doctor ? ` · ${visit.doctor}` : ''}`}</p>
          <p className="m-0">{`Checklist version ${template.number}`}</p>
          {last ? <Hint>{`Last filled ${formatDate(last.filled_at)} by ${last.filled_by_name ?? 'unknown'}, carried forward below`}</Hint> : null}
        </>
      }
      onReload={() => void Promise.all(queries.map((q) => q.refetch())).then(() => setReloads((n) => n + 1))}
    />
  )
}

/** A doctor's update: the latest answers against the assessment's own template version, saved as the next version. */
function UpdateMode({ patientId, assessmentId }: { patientId: number; assessmentId: number }) {
  const detail = useAssessment(assessmentId)
  const options = useAssessmentOptions()
  const [reloads, setReloads] = useState(0)
  const queries = [detail, options]
  const failed = queries.find((q) => q.isError)
  if (failed?.error) return <ErrorState message={errorText(failed.error)} onRetry={() => queries.filter((q) => q.isError).forEach((q) => void q.refetch())} />
  if (!detail.data || !options.data) return <Loading />
  const d = detail.data
  if (d.assessment.patient_id !== patientId) return <Note>There is no such assessment for this patient.</Note>
  const person = d.assessment.patient
  return (
    <AssessmentEditor
      key={`${d.assessment.id}:${d.assessment.version}:${reloads}`}
      head={<PageHeader title={`Initial assessment · ${person?.full_name ?? 'Patient'}`} description={person?.patient_number} />}
      template={d.template}
      options={options.data}
      initial={contentOf(d)}
      saveLabel="Save new version"
      path={`/assessments/${assessmentId}/versions`}
      extra={{ version: d.assessment.version }}
      side={
        <>
          <p className="m-0">{`Visit ${d.assessment.visit_number ?? '—'}`}</p>
          <p className="m-0">{`Checklist version ${d.template.number}`}</p>
          <Hint>{`Saving makes version ${d.latest.number + 1}. Version ${d.latest.number} stays readable.`}</Hint>
        </>
      }
      onReload={() => void Promise.all(queries.map((q) => q.refetch())).then(() => setReloads((n) => n + 1))}
    />
  )
}

/** The latest version of an assessment as form content, without the values that are no longer in use (a new version
 *  cannot hold them). */
function contentOf(d: Detail): Content {
  const l = d.latest
  const active = (list: { id: number; is_active: boolean }[]) => list.filter((n) => n.is_active).map((n) => n.id)
  return {
    primary_concern_id: l.primary_concern?.is_active ? l.primary_concern.id : null,
    secondary_concern_ids: active(l.secondary_concerns),
    treatment_interest_ids: active(l.treatment_interests),
    area_ids: active(l.areas),
    observations: l.observations,
    answers: l.answers,
  }
}

type State = {
  primary: string
  secondary: number[]
  interests: number[]
  areas: number[]
  observations: string
  answers: Record<number, AnswerValue>
}
type Errors = {
  primary?: string
  secondary?: string
  interests?: string
  areas?: string
  observations?: string
  questions: Record<number, string>
}
type Refusal = { message: string; assessmentId: number | null; reload: boolean }

const within = (ids: number[], list: { id: number }[]) => ids.filter((id) => list.some((n) => n.id === id))

function initialState(content: Content | null, template: TemplateVersion, options: Options): State {
  const answers: Record<number, AnswerValue> = {}
  for (const q of template.questions) {
    if (!q.is_active) continue
    const given = content?.answers.find((a: ApiAnswer) => a.question_id === q.id)
    const value = answerValue(given)
    answers[q.id] = { ...value, option_ids: value.option_ids.filter((id) => q.options.some((o) => o.id === id && o.is_active)) }
  }
  return {
    primary: content?.primary_concern_id && options.concerns.some((c) => c.id === content.primary_concern_id) ? String(content.primary_concern_id) : '',
    secondary: within(content?.secondary_concern_ids ?? [], options.concerns),
    interests: within(content?.treatment_interest_ids ?? [], options.treatment_categories),
    areas: within(content?.area_ids ?? [], options.areas),
    observations: content?.observations ?? '',
    answers,
  }
}

const answered = (a: AnswerValue | undefined): boolean => !!a && (a.text_value.trim() !== '' || a.yes_no !== null || a.option_ids.length > 0)

/** The answers worth sending (an empty one is left out), in the checklist's order. */
function answersOf(state: State, template: TemplateVersion): Record<string, unknown>[] {
  const out: Record<string, unknown>[] = []
  for (const q of template.questions) {
    const a = state.answers[q.id]
    if (!q.is_active || !a || !answered(a)) continue
    if (q.kind === 'free_text') out.push({ question_id: q.id, text_value: a.text_value.trim() })
    else if (q.kind === 'yes_no') out.push({ question_id: q.id, yes_no: a.yes_no })
    else out.push({ question_id: q.id, option_ids: a.option_ids })
  }
  return out
}

/** Which field a refusal names: the fixed fields by name, an answer by its place in what was sent. */
function place(err: ApiError, sent: number[]): { field: keyof Omit<Errors, 'questions'> } | { question: number } | null {
  const field = err.field ?? ''
  if (field === 'primary_concern_id') return { field: 'primary' }
  if (field.startsWith('secondary_concern_ids')) return { field: 'secondary' }
  if (field.startsWith('treatment_interest_ids')) return { field: 'interests' }
  if (field.startsWith('area_ids')) return { field: 'areas' }
  if (field === 'observations') return { field: 'observations' }
  const at = /^answers\[(\d+)\]/.exec(field)
  if (at) {
    const id = sent[Number(at[1])]
    return id === undefined ? null : { question: id }
  }
  const id = err.details?.question_id
  return field.startsWith('answers') && typeof id === 'number' ? { question: id } : null
}

function AssessmentEditor({
  head, template, options, initial, saveLabel, path, extra, side, onReload,
}: {
  head: ReactNode
  template: TemplateVersion
  options: Options
  initial: Content | null
  saveLabel: string
  path: string
  extra: Record<string, unknown>
  side: ReactNode
  onReload: () => void
}) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const requestId = useRequestId()
  const [state, setState] = useState<State>(() => initialState(initial, template, options))
  const [errors, setErrors] = useState<Errors>({ questions: {} })
  const [refusal, setRefusal] = useState<Refusal | null>(null)
  const labelled = (list: { id: number; name: string }[]) => list.map((n) => ({ id: n.id, label: n.name }))
  const questions = questionDefinitions(template.questions.filter((q) => q.is_active)).map((q) => ({ ...q, options: q.options.filter((o) => o.is_active) }))
  const patch = (part: Partial<State>) => setState((s) => ({ ...s, ...part }))

  const save = useMutation({
    mutationFn: ({ body }: { body: Record<string, unknown>; sent: number[] }) =>
      api<{ assessment: { id: number } }>(path, { json: body, idempotencyKey: requestId.idFor(body) }),
    onSuccess: async (result) => {
      requestId.forget()
      await client.invalidateQueries({ queryKey: keys.all })
      navigate(`/reception/assessments/${result.assessment.id}`)
    },
    onError: (err, { sent }) => {
      if (!(err instanceof ApiError)) return setRefusal({ message: errorText(err), assessmentId: null, reload: false })
      const where = place(err, sent)
      if (where && 'field' in where) return setErrors({ questions: {}, [where.field]: err.message })
      if (where) return setErrors({ questions: { [where.question]: err.message } })
      const id = err.details?.assessment_id
      setRefusal({ message: err.message, assessmentId: typeof id === 'number' ? id : null, reload: err.code === 'stale_record' || err.code === 'checklist_changed' })
    },
  })

  function submit() {
    const found: Errors = { questions: {} }
    if (state.primary === '') found.primary = 'Choose the main reason for the visit.'
    for (const q of template.questions) {
      if (q.is_active && q.required && !answered(state.answers[q.id])) found.questions[q.id] = 'Answer this question.'
    }
    setRefusal(null)
    setErrors(found)
    if (found.primary || Object.keys(found.questions).length > 0) return
    const answers = answersOf(state, template)
    const body = {
      ...extra,
      primary_concern_id: Number(state.primary),
      secondary_concern_ids: state.secondary,
      treatment_interest_ids: state.interests,
      area_ids: state.areas,
      observations: state.observations.trim() === '' ? null : state.observations.trim(),
      answers,
    }
    save.mutate({ body, sent: answers.map((a) => a.question_id as number) })
  }

  return (
    <form
      className="flex flex-col gap-[18px]"
      noValidate
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      {head}
      <div className="grid items-start gap-[18px] lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card aria-label="Assessment form">
          <CardBody className="flex flex-col gap-[18px]">
            <Select
              label="Main reason for the visit"
              required
              value={state.primary}
              error={errors.primary}
              onChange={(e) => patch({ primary: e.target.value })}
              options={[{ value: '', label: 'Choose…' }, ...options.concerns.map((c) => ({ value: String(c.id), label: c.name }))]}
            />
            <CheckGrid legend="Other concerns" options={labelled(options.concerns)} selected={state.secondary} error={errors.secondary} onChange={(secondary) => patch({ secondary })} />
            <CheckGrid legend="Treatments of interest" options={labelled(options.treatment_categories)} selected={state.interests} error={errors.interests} onChange={(interests) => patch({ interests })} />
            <CheckGrid legend="Areas of concern" options={labelled(options.areas)} selected={state.areas} error={errors.areas} onChange={(areas) => patch({ areas })} />
            {questions.map((q) => (
              <QuestionField
                key={q.id}
                question={q}
                value={state.answers[q.id] ?? NO_ANSWER}
                error={errors.questions[q.id]}
                onChange={(value) => patch({ answers: { ...state.answers, [q.id]: value } })}
              />
            ))}
            <TextArea label="Reception observations" rows={3} value={state.observations} error={errors.observations} onChange={(e) => patch({ observations: e.target.value })} />
          </CardBody>
        </Card>
        <Card aria-label="Visit and checklist">
          <CardHead title="Visit and checklist" />
          <CardBody className="flex flex-col gap-3">
            {side}
            {refusal ? (
              <Note tone="error">
                {refusal.message}
                {refusal.assessmentId !== null ? (
                  <>
                    {' '}
                    <Link to={`/reception/assessments/${refusal.assessmentId}`}>View the assessment</Link>
                  </>
                ) : null}
                {refusal.reload ? (
                  <div className="mt-2">
                    <Button size="sm" onClick={onReload}>
                      Reload the form
                    </Button>
                  </div>
                ) : null}
              </Note>
            ) : null}
            <Button type="submit" variant="primary" size="big" busy={save.isPending}>
              {saveLabel}
            </Button>
            <Button onClick={() => navigate(-1)}>Cancel</Button>
          </CardBody>
        </Card>
      </div>
    </form>
  )
}
