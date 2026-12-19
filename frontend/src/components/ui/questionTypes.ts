// The shapes a checklist question and its answer have on screen (QuestionField and the screens that hold answers).

export type QuestionKind = 'single_choice' | 'multiple_choice' | 'free_text' | 'yes_no'
export type QuestionDefinition = {
  id: number
  text: string
  kind: QuestionKind
  required: boolean
  is_active: boolean
  options: { id: number; label: string; is_active: boolean }[]
}
/** The answer to one question: free text, yes/no (null = not answered), or the chosen option ids. */
export type AnswerValue = { text_value: string; yes_no: boolean | null; option_ids: number[] }
export const NO_ANSWER: AnswerValue = { text_value: '', yes_no: null, option_ids: [] }
