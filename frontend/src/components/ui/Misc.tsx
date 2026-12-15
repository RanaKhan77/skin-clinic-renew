import type { ReactNode } from 'react'
import { initials } from '../../lib/format'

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

export function Note({ tone = 'warn', children }: { tone?: keyof typeof NOTE; children: ReactNode }) {
  return (
    <div role={tone === 'error' ? 'alert' : undefined} className={`rounded-[10px] px-3.5 py-3 text-[13px] ${NOTE[tone]}`}>
      {children}
    </div>
  )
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

export function BrandMark() {
  return (
    <span
      aria-hidden="true"
      className="grid h-[34px] w-[34px] flex-none place-items-center rounded-[9px] bg-gradient-to-br from-accent to-accent-dark font-bold text-white shadow-[0_2px_6px_rgba(15,118,110,.35)]"
    >
      R
    </span>
  )
}
