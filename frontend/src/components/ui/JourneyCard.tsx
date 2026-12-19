import { useId, type ReactNode } from 'react'

/**
 * The prototype's journey card (.journey): the treatment with its status, a progress bar and a few
 * muted lines. The whole card is one button that opens the journey; ``selected`` marks the open one.
 * ``label`` names the button; its status, progress and lines describe it (aria-describedby).
 */
export function JourneyCard({
  title,
  subtitle,
  status,
  progress,
  lines = [],
  selected,
  label,
  onOpen,
}: {
  title: ReactNode
  subtitle?: ReactNode
  status: ReactNode
  progress?: ReactNode
  lines?: ReactNode[]
  selected?: boolean
  /** The button's name for screen readers. */
  label: string
  onOpen: () => void
}) {
  const id = useId()
  const described = [`${id}-status`, progress ? `${id}-progress` : null, ...lines.map((_, i) => `${id}-line-${i}`)]
  return (
    <button
      type="button"
      className="journey-card"
      aria-label={label}
      aria-describedby={described.filter(Boolean).join(' ')}
      aria-pressed={selected}
      onClick={onOpen}
    >
      <span className="flex items-start justify-between gap-2">
        <span className="flex min-w-0 flex-col">
          <b>{title}</b>
          {subtitle ? <span className="text-[12.5px] text-muted">{subtitle}</span> : null}
        </span>
        <span id={`${id}-status`}>{status}</span>
      </span>
      {progress ? (
        <span id={`${id}-progress`} className="contents">
          {progress}
        </span>
      ) : null}
      {lines.map((line, i) => (
        <span key={i} id={`${id}-line-${i}`} className="text-[12.5px] text-muted">
          {line}
        </span>
      ))}
    </button>
  )
}
