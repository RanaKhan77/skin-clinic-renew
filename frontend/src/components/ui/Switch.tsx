import { forwardRef, type InputHTMLAttributes } from 'react'

export type SwitchProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'role'> & {
  /** Accessible name; the row beside the switch shows it (prototype: switch-row). */
  label: string
}

/** The prototype's on/off switch: a checkbox with the switch role, so keyboard and screen readers
 *  treat it as a switch (Space toggles it). */
export const Switch = forwardRef<HTMLInputElement, SwitchProps>(function Switch(
  { label, disabled, className = '', checked, defaultChecked, ...rest },
  ref,
) {
  return (
    <span className={`relative inline-flex h-6 w-[42px] flex-none ${disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'} ${className}`}>
      <input
        ref={ref}
        type="checkbox"
        role="switch"
        aria-label={label}
        // Native checked state leads; aria-checked mirrors the value given (lint: switch role).
        aria-checked={Boolean(checked ?? defaultChecked)}
        checked={checked}
        defaultChecked={defaultChecked}
        disabled={disabled}
        className="peer absolute inset-0 z-[1] m-0 h-full w-full cursor-[inherit] opacity-0"
        {...rest}
      />
      <span
        aria-hidden="true"
        className="absolute inset-0 rounded-full bg-control transition-colors after:absolute after:top-[3px] after:left-[3px] after:h-[18px] after:w-[18px] after:rounded-full after:bg-card after:transition-[left] after:content-[''] peer-checked:bg-accent peer-checked:after:left-[21px] peer-focus-visible:outline-3 peer-focus-visible:outline-accent/30"
      />
    </span>
  )
})
