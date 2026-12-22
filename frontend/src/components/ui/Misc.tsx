import type { ReactNode } from 'react'
import { initials } from '../../lib/format'
import { Icon, type IconName } from './Icon'

/** Status colours: one meaning per colour everywhere (prototype rule). */
export type Tone = 'grey' | 'amber' | 'blue' | 'rose' | 'green' | 'teal'
const TONE: Record<Tone, string> = {
  grey: 'bg-grey-bg text-grey',
  amber: 'bg-amber-bg text-amber',
  blue: 'bg-blue-bg text-blue',
  rose: 'bg-rose-bg text-rose',
  green: 'bg-green-bg text-green',
  teal: 'bg-accent-soft text-accent-dark',
}

export function Badge({ tone = 'grey', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-[5px] whitespace-nowrap rounded-full px-[9px] py-[3px] text-[12px] font-semibold ${TONE[tone]}`}
    >
      <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-current" />
      {children}
    </span>
  )
}

const NOTE = {
  warn: 'bg-amber-bg text-[#5c3a0b]',
  info: 'bg-blue-bg text-[#173e7a]',
  ok: 'bg-green-bg text-green',
  error: 'bg-rose-bg text-rose',
}

/** A note. With ``label`` it is a named group (the list of possible duplicates), so a screen reader
 *  can find it. */
export function Note({ tone = 'warn', label, children }: { tone?: keyof typeof NOTE; label?: string; children: ReactNode }) {
  const look = `rounded-[10px] px-3.5 py-3 text-[13px] ${NOTE[tone]}`
  if (label)
    return (
      <fieldset aria-label={label} className={`m-0 min-w-0 border-0 ${look}`}>
        {children}
      </fieldset>
    )
  return (
    <div role={tone === 'error' ? 'alert' : undefined} className={look}>
      {children}
    </div>
  )
}

/** A short muted line of help under or beside a control. */
export function Hint({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <p className={`m-0 text-[12.5px] text-muted ${className}`}>{children}</p>
}

export function Avatar({ name }: { name: string }) {
  return (
    <span
      aria-hidden="true"
      className="grid h-[34px] w-[34px] flex-none place-items-center rounded-full bg-grey-bg text-[12.5px] font-semibold text-grey"
    >
      {initials(name)}
    </span>
  )
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-5 gap-y-3">
      <div>
        <h1>{title}</h1>
        {description ? <p className="mt-1 mb-0 text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}

/** The brand mark; ``onMenu`` is the flat light-teal tile used on the navy menu. */
export function BrandMark({ onMenu = false }: { onMenu?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={`grid h-[34px] w-[34px] flex-none place-items-center rounded-[9px] font-bold ${
        onMenu
          ? 'bg-side-accent text-side'
          : 'bg-gradient-to-br from-accent to-accent-dark text-white shadow-[0_2px_6px_rgba(15,118,110,.35)]'
      }`}
    >
      R
    </span>
  )
}

/** The brand mark with the product name and a muted line beside it (sign-in page). */
export function BrandLockup({ name, tagline, className = '' }: { name: ReactNode; tagline?: ReactNode; className?: string }) {
  return (
    <div className={`flex items-center justify-center gap-2.5 ${className}`}>
      <BrandMark />
      <span>
        <b className="block text-[15px]">{name}</b>
        {tagline ? <span className="text-[12px] text-muted">{tagline}</span> : null}
      </span>
    </div>
  )
}

/** The heading of a stand-alone form (sign in, screen locked), with an optional teal icon. */
export function FormTitle({ id, icon, className = '', children }: { id?: string; icon?: IconName; className?: string; children: ReactNode }) {
  if (!icon) {
    return (
      <h1 id={id} className={`text-[20px] ${className}`}>
        {children}
      </h1>
    )
  }
  return (
    <div className={`flex items-center gap-2.5 text-accent-dark ${className}`}>
      <Icon name={icon} className="h-6 w-6" />
      <h1 id={id} className="text-[20px]">
        {children}
      </h1>
    </div>
  )
}

/** A muted paragraph of body text (the line under a form title). */
export function Lead({ className = '', children }: { className?: string; children: ReactNode }) {
  return <p className={`text-muted ${className}`}>{children}</p>
}

/** A word in body text shown in the full text colour (a username inside a muted line). */
export function Emphasis({ children }: { children: ReactNode }) {
  return <b className="text-text">{children}</b>
}

/** A small faint centred line under a form (where to get help). */
export function Footnote({ className = '', children }: { className?: string; children: ReactNode }) {
  return <p className={`text-center text-[12.5px] text-faint ${className}`}>{children}</p>
}
