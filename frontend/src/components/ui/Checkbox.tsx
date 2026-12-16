import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react'

export type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & {
  label: ReactNode
  /** Keeps the label for screen readers only (a grid cell whose row and column say what it is). */
  hideLabel?: boolean
  /** "chip": a bordered pill, as the prototype's choice lists in forms. */
  variant?: 'plain' | 'chip'
}

/** A labelled checkbox; the whole label is the click target. */
export const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>(function Checkbox(
  { label, hideLabel = false, variant = 'plain', className = '', disabled, ...rest },
  ref,
) {
  const shape =
    variant === 'chip'
      ? 'min-h-[34px] rounded-full border border-line bg-card px-3.5 py-1.5 text-grey has-[:checked]:border-transparent has-[:checked]:bg-accent-soft has-[:checked]:font-semibold has-[:checked]:text-accent-dark'
      : 'text-text'
  return (
    <label
      className={`inline-flex items-center gap-2 text-[13.5px] ${disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'} ${shape} ${className}`}
    >
      <input ref={ref} type="checkbox" disabled={disabled} className="h-[18px] w-[18px] flex-none cursor-[inherit]" {...rest} />
      <span className={hideLabel ? 'sr-only' : undefined}>{label}</span>
    </label>
  )
})
