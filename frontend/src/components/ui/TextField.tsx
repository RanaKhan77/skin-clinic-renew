import { forwardRef, useId, type InputHTMLAttributes, type ReactNode } from 'react'

export const controlClass =
  'h-10 w-full rounded-control border border-control bg-card px-3 text-[14px] text-text placeholder:text-faint focus:border-accent focus:outline-3 focus:outline-offset-1 focus:outline-accent/25 disabled:bg-bg aria-[invalid=true]:border-rose'

export type TextFieldProps = InputHTMLAttributes<HTMLInputElement> & {
  label: ReactNode
  hint?: ReactNode
  /** Message from screen validation or from the server's error.field (TR-FE-06). */
  error?: string
  required?: boolean
}

/** A field's label, for a control that is not a TextField (the lock screen's password). */
export function FieldLabel({ htmlFor, children }: { htmlFor: string; children: ReactNode }) {
  return (
    <label htmlFor={htmlFor} className="text-[13px] font-medium text-label">
      {children}
    </label>
  )
}

/** A labelled input. The label, hint and error are tied to the input for screen readers. */
export const TextField = forwardRef<HTMLInputElement, TextFieldProps>(function TextField(
  { label, hint, error, required, id, className = '', ...rest },
  ref,
) {
  const auto = useId()
  const inputId = id ?? auto
  const hintId = hint ? `${inputId}-hint` : undefined
  const errorId = error ? `${inputId}-error` : undefined
  return (
    <div className={`flex min-w-0 flex-col gap-[5px] ${className}`}>
      <FieldLabel htmlFor={inputId}>
        {label}
        {required ? (
          <span className="text-rose" aria-hidden="true">
            {' '}
            *
          </span>
        ) : null}
      </FieldLabel>
      <input
        ref={ref}
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-required={required || undefined}
        aria-describedby={[hintId, errorId].filter(Boolean).join(' ') || undefined}
        className={controlClass}
        {...rest}
      />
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
