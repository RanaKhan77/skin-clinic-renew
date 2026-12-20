import type { ReactNode } from 'react'
import type { Tone } from './Misc'

const VALUE: Record<Tone, string> = {
  grey: 'text-text',
  amber: 'text-amber',
  blue: 'text-blue',
  rose: 'text-rose',
  green: 'text-green',
  teal: 'text-accent-dark',
}

/** A count with its label and a short note under it (prototype .stat): the day's figures on a queue. Named
 *  "label: value" for screen readers. */
export function StatCard({ label, value, note, tone = 'grey' }: { label: string; value: number | string; note?: ReactNode; tone?: Tone }) {
  return (
    <fieldset aria-label={`${label}: ${value}`} className="m-0 min-w-0 rounded-card border border-line bg-card px-4 py-3.5 shadow-card">
      <div className="text-[12.5px] text-muted">{label}</div>
      <div className={`mt-1 text-[24px] font-semibold ${VALUE[tone]}`}>{value}</div>
      {note ? <div className="text-[12px] text-muted">{note}</div> : null}
    </fieldset>
  )
}
