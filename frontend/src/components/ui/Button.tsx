import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react'
import { Icon, type IconName } from './Icon'
import { Spinner } from './Spinner'

type Variant = 'default' | 'primary' | 'ghost' | 'danger'
type Size = 'sm' | 'md' | 'big'

const VARIANT: Record<Variant, string> = {
  default: 'border-control bg-card text-text hover:bg-bg',
  primary:
    'border-accent bg-accent font-semibold text-white shadow-[0_1px_2px_rgba(15,118,110,.25),inset_0_1px_0_rgba(255,255,255,.12)] hover:bg-accent-dark hover:border-accent-dark',
  ghost: 'border-transparent bg-transparent text-accent-dark hover:bg-bg',
  danger: 'border-control bg-card text-rose hover:bg-rose-bg',
}
const SIZE: Record<Size, string> = {
  sm: 'h-[34px] px-3 text-[13px]',
  md: 'h-10 px-4 text-[14px]',
  big: 'h-[46px] px-[22px] text-[15px]',
}

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  size?: Size
  icon?: IconName
  /** Shows a spinner and blocks a second click while an action runs (TR-FE-06). */
  busy?: boolean
  children?: ReactNode
  ref?: Ref<HTMLButtonElement>
}

export function Button({
  variant = 'default',
  size = 'md',
  icon,
  busy = false,
  disabled,
  className = '',
  children,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-control border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${VARIANT[variant]} ${SIZE[size]} ${className}`}
      {...rest}
    >
      {busy ? <Spinner /> : icon ? <Icon name={icon} className="h-4 w-4" /> : null}
      {children}
    </button>
  )
}
