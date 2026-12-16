import { forwardRef, useId, type ReactNode, type SelectHTMLAttributes } from 'react'
import { controlClass } from './TextField'

export type SelectProps = SelectHTMLAttributes<HTMLSelectElement> & {
  label: ReactNode
  hint?: ReactNode
  error?: string
  required?: boolean
  options: { value: string | number; label: string }[]
}

/** A labelled drop-down list; label, hint and error are tied to it as in TextField. */
export const Select = forwardRef<HTMLSelectElement, SelectProps>(function Select(
  { label, hint, error, required, id, className = '', options, ...rest },
  ref,
) {
  const auto = useId()
  const selectId = id ?? auto
  const hintId = hint ? `${selectId}-hint` : undefined
  const errorId = error ? `${selectId}-error` : undefined
  return (
    <div className={`flex min-w-0 flex-col gap-[5px] ${className}`}>
      <label htmlFor={selectId} className="text-[13px] font-medium text-label">
        {label}
        {required ? (
          <span className="text-rose" aria-hidden="true">
            {' '}
            *
          </span>
        ) : null}
      </label>
      <select
        ref={ref}
        id={selectId}
        aria-invalid={error ? true : undefined}
        aria-required={required || undefined}
        aria-describedby={[hintId, errorId].filter(Boolean).join(' ') || undefined}
        className={controlClass}
        {...rest}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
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
    </div>
  )
})
