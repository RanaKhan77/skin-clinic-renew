import { useId, type ReactNode } from 'react'
import { Checkbox } from './Checkbox'

export type CheckGridOption = { id: number; label: string; inactive?: boolean }

/**
 * A labelled group of checkboxes in columns (the prototype's checkgrid): the legend names the group,
 * ``selected`` holds the chosen option ids, and a value no longer in use is marked "(inactive)" so an
 * old answer still reads. A hint and an error are tied to the group.
 */
export function CheckGrid({
  legend,
  options,
  selected,
  onChange,
  error,
  hint,
  required,
  disabled,
}: {
  legend: ReactNode
  options: CheckGridOption[]
  selected: number[]
  onChange?: (ids: number[]) => void
  error?: string
  hint?: ReactNode
  required?: boolean
  disabled?: boolean
}) {
  const base = useId()
  const hintId = hint ? `${base}-hint` : undefined
  const errorId = error ? `${base}-error` : undefined
  const toggle = (id: number) => onChange?.(selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id])
  return (
    <fieldset
      aria-invalid={error ? true : undefined}
      aria-required={required || undefined}
      aria-describedby={[hintId, errorId].filter(Boolean).join(' ') || undefined}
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
      <div className="grid grid-cols-[repeat(auto-fill,minmax(190px,1fr))] gap-x-3.5 gap-y-2">
        {options.map((o) => (
          <Checkbox
            key={o.id}
            label={o.inactive ? `${o.label} (inactive)` : o.label}
            checked={selected.includes(o.id)}
            disabled={disabled}
            onChange={() => toggle(o.id)}
          />
        ))}
      </div>
      {hint ? (
        <span id={hintId} className="text-[12px] text-faint">
          {hint}
        </span>
      ) : null}
      {error ? (
        <span id={errorId} role="alert" className="text-[12.5px] font-medium text-rose">
          {error}
        </span>
      ) : null}
    </fieldset>
  )
}
