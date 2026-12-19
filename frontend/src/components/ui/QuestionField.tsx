import { useId, type ReactNode } from 'react'
import { CheckGrid } from './CheckGrid'
import type { AnswerValue, QuestionDefinition } from './questionTypes'
import { TextArea } from './TextField'

function Radio({ name, label, checked, disabled, onChange }: { name: string; label: string; checked: boolean; disabled?: boolean; onChange: () => void }) {
  return (
    <label className={`inline-flex items-center gap-2 text-[13.5px] ${disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'}`}>
      <input type="radio" name={name} checked={checked} disabled={disabled} onChange={onChange} className="h-[18px] w-[18px] flex-none cursor-[inherit]" />
      <span>{label}</span>
    </label>
  )
}

function RadioGroup({ legend, required, error, disabled, children }: { legend: string; required: boolean; error?: string; disabled?: boolean; children: ReactNode }) {
  const errorId = `${useId()}-error`
  return (
    <fieldset
      role="radiogroup"
      aria-required={required || undefined}
      aria-invalid={error ? true : undefined}
      aria-describedby={error ? errorId : undefined}
      disabled={disabled}
      className="m-0 flex min-w-0 flex-col gap-[5px] border-0 p-0"
    >
      <legend className="mb-[5px] p-0 text-[13px] font-medium text-label">
        {legend}
        {required ? (
          <span className="text-rose" aria-hidden="true">
            {' '}
            *
          </span>
        ) : null}
      </legend>
      <div className="flex flex-wrap gap-x-5 gap-y-2">{children}</div>
      {error ? (
        <span id={errorId} role="alert" className="text-[12.5px] font-medium text-rose">
          {error}
        </span>
      ) : null}
    </fieldset>
  )
}

/**
 * One question of a checklist by its kind: free text is a text box, yes/no and single choice are radio
 * groups, multiple choice is a check grid. A required question is marked and announced; an option no
 * longer in use is marked "(inactive)". The assessment form and the builder's preview both use it.
 */
export function QuestionField({
  question,
  value,
  onChange,
  error,
  disabled,
}: {
  question: QuestionDefinition
  value: AnswerValue
  onChange?: (value: AnswerValue) => void
  error?: string
  disabled?: boolean
}) {
  const group = useId()
  const set = (part: Partial<AnswerValue>) => onChange?.({ ...value, ...part })
  const label = (o: { label: string; is_active: boolean }) => (o.is_active ? o.label : `${o.label} (inactive)`)
  if (question.kind === 'free_text') {
    return (
      <TextArea
        label={question.text}
        required={question.required}
        error={error}
        disabled={disabled}
        value={value.text_value}
        onChange={(e) => set({ text_value: e.target.value })}
      />
    )
  }
  if (question.kind === 'yes_no') {
    return (
      <RadioGroup legend={question.text} required={question.required} error={error} disabled={disabled}>
        <Radio name={group} label="Yes" checked={value.yes_no === true} onChange={() => set({ yes_no: true })} />
        <Radio name={group} label="No" checked={value.yes_no === false} onChange={() => set({ yes_no: false })} />
      </RadioGroup>
    )
  }
  if (question.kind === 'single_choice') {
    return (
      <RadioGroup legend={question.text} required={question.required} error={error} disabled={disabled}>
        {question.options.map((o) => (
          <Radio key={o.id} name={group} label={label(o)} checked={value.option_ids.includes(o.id)} onChange={() => set({ option_ids: [o.id] })} />
        ))}
      </RadioGroup>
    )
  }
  return (
    <CheckGrid
      legend={question.text}
      required={question.required}
      error={error}
      disabled={disabled}
      options={question.options.map((o) => ({ id: o.id, label: o.label, inactive: !o.is_active }))}
      selected={value.option_ids}
      onChange={(ids) => set({ option_ids: ids })}
    />
  )
}
