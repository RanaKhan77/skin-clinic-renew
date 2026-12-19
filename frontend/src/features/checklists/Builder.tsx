import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardFoot, CardHead } from '../../components/ui/Card'
import { Checkbox } from '../../components/ui/Checkbox'
import { SummaryBox } from '../../components/ui/Detail'
import { Badge, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { errorText, isChoice, keys, KIND_OPTIONS, type SaveResult, type VersionRow } from './checklistsApi'
import { draftOf, move, newOption, newQuestion, payloadOf, withKind, type DraftOption, type DraftQuestion } from './draft'
import { Preview } from './Preview'

/** The builder of the current version (PRD #70 req. 2; REQ-ASM-010, BR-ASM-010, BR-ASM-011): the questions in order, each
 *  with its text, kind, required and active, and the options of a choice question. One save sends the whole version
 *  with the counter it loaded; an unused version is changed in place, a used one makes the next version. Removal is
 *  deactivation: a saved question or option stays in the list. Reordering is by buttons (no drag-only control). */
export function Builder({
  templateId, current, onSaved, onReload,
}: {
  templateId: number
  current: VersionRow
  onSaved: (message: string) => void
  onReload: () => void
}) {
  const client = useQueryClient()
  const requestId = useRequestId()
  const [draft, setDraft] = useState<DraftQuestion[]>(() => draftOf(current.questions))
  const [preview, setPreview] = useState(false)
  const [refusal, setRefusal] = useState<{ message: string; stale: boolean } | null>(null)

  const save = useMutation({
    mutationFn: (body: { version: number; questions: ReturnType<typeof payloadOf> }) =>
      api<SaveResult>(`/checklists/${templateId}/versions/current`, { method: 'PUT', json: body, idempotencyKey: requestId.idFor(body) }),
    onSuccess: async (result) => {
      requestId.forget()
      setRefusal(null)
      onSaved(result.created ? `Saved as version ${result.number}. The earlier version and its answers are unchanged.` : 'Saved.')
      await client.invalidateQueries({ queryKey: keys.all })
    },
    onError: (err) => {
      const at = err instanceof ApiError ? /^questions\[(\d+)\]/.exec(err.field ?? '') : null
      const prefix = at ? `Question ${Number(at[1]) + 1}: ` : ''
      setRefusal({ message: `${prefix}${errorText(err)}`, stale: err instanceof ApiError && err.code === 'stale_record' })
    },
  })

  const change = (index: number, next: DraftQuestion) => setDraft((d) => d.map((q, i) => (i === index ? next : q)))
  const questionsOf = (d: DraftQuestion[]) =>
    d.map((q) => ({ key: q.uid, text: q.text, kind: q.kind, required: q.required, is_active: q.is_active, options: q.options.map((o) => ({ key: o.uid, label: o.label, is_active: o.is_active })) }))

  if (preview) {
    return (
      <div className="flex flex-col gap-3">
        <div>
          <Button onClick={() => setPreview(false)}>Back to editing</Button>
        </div>
        <Preview questions={questionsOf(draft)} />
      </div>
    )
  }
  return (
    <Card aria-label="Builder">
      <CardHead
        title="Questions"
        actions={
          <Button size="sm" onClick={() => setPreview(true)}>
            Preview
          </Button>
        }
      />
      <div className="flex flex-col gap-3 p-[18px]">
        {current.used ? <Note tone="info">{`This version is in use: saving creates version ${current.number + 1}. Version ${current.number} and its answers stay as they are.`}</Note> : null}
        {refusal ? (
          <Note tone="error">
            {refusal.message}
            {refusal.stale ? (
              <div className="mt-2">
                <Button size="sm" onClick={onReload}>
                  Reload the checklist
                </Button>
              </div>
            ) : null}
          </Note>
        ) : null}
        {draft.length === 0 ? <Note tone="info">There are no questions yet. Add the first question.</Note> : null}
        {draft.map((q, i) => (
          <QuestionEditor
            key={q.uid}
            number={i + 1}
            question={q}
            first={i === 0}
            last={i === draft.length - 1}
            onChange={(next) => change(i, next)}
            onMove={(by) => setDraft((d) => move(d, i, by))}
            onRemove={() => setDraft((d) => d.filter((_, j) => j !== i))}
          />
        ))}
      </div>
      <CardFoot>
        <Button onClick={() => setDraft((d) => [...d, newQuestion()])}>Add question</Button>
        <Button
          variant="primary"
          busy={save.isPending}
          onClick={() => {
            setRefusal(null)
            save.mutate({ version: current.version, questions: payloadOf(draft) })
          }}
        >
          Save checklist
        </Button>
      </CardFoot>
    </Card>
  )
}

function QuestionEditor({
  number, question, first, last, onChange, onMove, onRemove,
}: {
  number: number
  question: DraftQuestion
  first: boolean
  last: boolean
  onChange: (next: DraftQuestion) => void
  onMove: (by: -1 | 1) => void
  onRemove: () => void
}) {
  const set = (part: Partial<DraftQuestion>) => onChange({ ...question, ...part })
  const setOption = (index: number, next: DraftOption) => set({ options: question.options.map((o, i) => (i === index ? next : o)) })
  return (
    <SummaryBox label={`Question ${number}`}>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2">
            <b>{`Question ${number}`}</b>
            {question.is_active ? null : <Badge tone="grey">Inactive</Badge>}
          </span>
          <span className="flex items-center gap-1.5">
            <Button size="sm" aria-label="Move question up" disabled={first} onClick={() => onMove(-1)}>
              ↑
            </Button>
            <Button size="sm" aria-label="Move question down" disabled={last} onClick={() => onMove(1)}>
              ↓
            </Button>
            {question.question_key === undefined ? (
              <Button size="sm" variant="danger" onClick={onRemove}>
                Remove question
              </Button>
            ) : null}
          </span>
        </div>
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_200px]">
          <TextField label="Question text" value={question.text} onChange={(e) => set({ text: e.target.value })} />
          <Select label="Kind" value={question.kind} options={KIND_OPTIONS} onChange={(e) => onChange(withKind(question, e.target.value as DraftQuestion['kind']))} />
        </div>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          <Checkbox label="Required" checked={question.required} onChange={(e) => set({ required: e.target.checked })} />
          <Checkbox label="Question active" checked={question.is_active} onChange={(e) => set({ is_active: e.target.checked })} />
        </div>
        {isChoice(question.kind) ? (
          <div className="flex flex-col gap-2">
            {question.options.map((o, j) => (
              <OptionEditor
                key={o.uid}
                number={j + 1}
                option={o}
                first={j === 0}
                last={j === question.options.length - 1}
                onChange={(next) => setOption(j, next)}
                onMove={(by) => set({ options: move(question.options, j, by) })}
                onRemove={() => set({ options: question.options.filter((_, k) => k !== j) })}
              />
            ))}
            <div>
              <Button size="sm" onClick={() => set({ options: [...question.options, newOption()] })}>
                Add option
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </SummaryBox>
  )
}

function OptionEditor({
  number, option, first, last, onChange, onMove, onRemove,
}: {
  number: number
  option: DraftOption
  first: boolean
  last: boolean
  onChange: (next: DraftOption) => void
  onMove: (by: -1 | 1) => void
  onRemove: () => void
}) {
  return (
    <SummaryBox label={`Option ${number}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <TextField className="min-w-[200px] flex-1" hideLabel label="Option label" value={option.label} onChange={(e) => onChange({ ...option, label: e.target.value })} />
        <Checkbox label="Option active" checked={option.is_active} onChange={(e) => onChange({ ...option, is_active: e.target.checked })} />
        <span className="flex items-center gap-1.5">
          <Button size="sm" aria-label="Move option up" disabled={first} onClick={() => onMove(-1)}>
            ↑
          </Button>
          <Button size="sm" aria-label="Move option down" disabled={last} onClick={() => onMove(1)}>
            ↓
          </Button>
          {option.option_key === undefined ? (
            <Button size="sm" variant="danger" onClick={onRemove}>
              Remove option
            </Button>
          ) : null}
        </span>
      </div>
    </SummaryBox>
  )
}
