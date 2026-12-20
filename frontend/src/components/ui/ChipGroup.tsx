import { useId, type ReactNode } from 'react'

export type ChipOption = { id: number; label: string; inactive?: boolean }

/**
 * Toggle chips (prototype .chips): a named group of buttons, each pressed or not, for choosing any number of
 * values from a short list (diagnosis keywords, investigations). ``selected`` holds the chosen ids; a value no
 * longer in use is marked "(inactive)" so an old choice still reads.
 */
export function ChipGroup({
  label,
  options,
  selected,
  onChange,
  disabled,
  hint,
}: {
  label: string
  options: ChipOption[]
  selected: number[]
  onChange?: (ids: number[]) => void
  disabled?: boolean
  hint?: ReactNode
}) {
  const hintId = `${useId()}-hint`
  const toggle = (id: number) => onChange?.(selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id])
  return (
    <div className="flex min-w-0 flex-col gap-[5px]">
      <fieldset aria-label={label} aria-describedby={hint ? hintId : undefined} className="chips m-0 min-w-0 border-0 p-0">
        {options.map((o) => (
          <button key={o.id} type="button" className="chip" aria-pressed={selected.includes(o.id)} disabled={disabled} onClick={() => toggle(o.id)}>
            {o.inactive ? `${o.label} (inactive)` : o.label}
          </button>
        ))}
      </fieldset>
      {hint ? (
        <span id={hintId} className="text-[12px] text-faint">
          {hint}
        </span>
      ) : null}
    </div>
  )
}
