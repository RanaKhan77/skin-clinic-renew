import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint } from '../../components/ui/Misc'
import { QuestionField } from '../../components/ui/QuestionField'
import { NO_ANSWER, type QuestionKind } from '../../components/ui/questionTypes'

export type PreviewQuestion = {
  key: string | number
  text: string
  kind: QuestionKind
  required: boolean
  is_active: boolean
  options: { key: string | number; label: string; is_active: boolean }[]
}

/** The checklist as the assessment form shows it, read-only: the same question field, the active questions and options
 *  only. Nothing typed here is kept. */
export function Preview({ questions }: { questions: PreviewQuestion[] }) {
  const shown = questions.filter((q) => q.is_active)
  return (
    <Card aria-label="Preview">
      <CardHead title="Preview" />
      <CardBody className="flex flex-col gap-[18px]">
        <Hint>How the questions look on the assessment form. Nothing here is saved.</Hint>
        {shown.length === 0 ? <Hint>No active questions yet.</Hint> : null}
        {shown.map((q, i) => (
          <QuestionField
            key={q.key}
            disabled
            value={NO_ANSWER}
            question={{ id: i, text: q.text || '(no text yet)', kind: q.kind, required: q.required, is_active: true, options: q.options.filter((o) => o.is_active).map((o, j) => ({ id: j, label: o.label || '(no label yet)', is_active: true })) }}
          />
        ))}
      </CardBody>
    </Card>
  )
}
