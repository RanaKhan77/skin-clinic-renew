import type { ReactNode } from 'react'

export type TimelineEntry = { key: string | number; time: ReactNode; label: ReactNode; detail?: ReactNode }

/** A dated list, newest first: each entry has a time, a label and an optional muted line. */
export function Timeline({ label, items }: { label: string; items: TimelineEntry[] }) {
  return (
    <ol aria-label={label} className="timeline">
      {items.map((item) => (
        <li key={item.key}>
          <div className="text-[12.5px] text-faint">{item.time}</div>
          <div>{item.label}</div>
          {item.detail ? <div className="text-[12.5px] text-muted">{item.detail}</div> : null}
        </li>
      ))}
    </ol>
  )
}
