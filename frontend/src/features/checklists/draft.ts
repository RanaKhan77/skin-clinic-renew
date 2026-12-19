// The builder's draft of one checklist version: pure functions, so the screen only shows and asks (the server's
// plan_save is the one rule for what a save does). Removal is deactivation: a saved question or option is never
// left out of a save, an unsaved one can be dropped.
import type { QuestionKind } from '../../components/ui/questionTypes'
import { isChoice, type QuestionRow } from './checklistsApi'

export type DraftOption = { uid: string; option_key?: number; label: string; is_active: boolean }
export type DraftQuestion = {
  uid: string
  question_key?: number
  text: string
  kind: QuestionKind
  required: boolean
  is_active: boolean
  options: DraftOption[]
}

let counter = 0
const uid = () => `draft-${++counter}`

export function draftOf(questions: QuestionRow[]): DraftQuestion[] {
  return questions.map((q) => ({
    uid: uid(),
    question_key: q.question_key,
    text: q.text,
    kind: q.kind,
    required: q.required,
    is_active: q.is_active,
    options: q.options.map((o) => ({ uid: uid(), option_key: o.option_key, label: o.label, is_active: o.is_active })),
  }))
}

export const newQuestion = (): DraftQuestion => ({ uid: uid(), text: '', kind: 'free_text', required: false, is_active: true, options: [] })
export const newOption = (): DraftOption => ({ uid: uid(), label: '', is_active: true })

/** Swaps the item at ``index`` with its neighbour; an end stays where it is. */
export function move<T>(items: T[], index: number, by: -1 | 1): T[] {
  const to = index + by
  if (to < 0 || to >= items.length) return items
  const next = [...items]
  const [item] = next.splice(index, 1)
  next.splice(to, 0, item as T)
  return next
}

/** A question changed to a kind without options keeps its saved options, deactivated, and drops the unsaved ones. */
export function withKind(q: DraftQuestion, kind: QuestionKind): DraftQuestion {
  if (isChoice(kind)) return { ...q, kind }
  return { ...q, kind, options: q.options.filter((o) => o.option_key !== undefined).map((o) => ({ ...o, is_active: false })) }
}

/** The body of the save: the whole version in order. */
export function payloadOf(draft: DraftQuestion[]) {
  return draft.map((q) => ({
    ...(q.question_key !== undefined ? { question_key: q.question_key } : {}),
    text: q.text,
    kind: q.kind,
    required: q.required,
    is_active: q.is_active,
    options: q.options.map((o) => ({ ...(o.option_key !== undefined ? { option_key: o.option_key } : {}), label: o.label, is_active: o.is_active })),
  }))
}
