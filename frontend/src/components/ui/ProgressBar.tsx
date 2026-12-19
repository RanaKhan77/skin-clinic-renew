import type { ReactNode } from 'react'

/**
 * The prototype's progress bar (.progress) with its text: "3 of 6 sessions". The bar is a
 * progressbar for screen readers, named by ``name``; a count above the maximum fills the bar and
 * keeps its figure in the text.
 */
export function ProgressBar({ value, max, label, name }: { value: number; max: number; label: ReactNode; name?: string }) {
  const shown = Math.min(Math.max(value, 0), max)
  return (
    <div className="flex flex-col gap-1">
      <progress
        aria-label={name}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={shown}
        aria-valuetext={typeof label === 'string' ? label : undefined}
        value={shown}
        max={max}
        className="progress-track"
      />
      <span className="text-[12.5px] text-muted">{label}</span>
    </div>
  )
}
