import type { ReactNode } from 'react'

export type VersionListItem = { key: string | number; title: ReactNode; sub?: ReactNode; badge?: ReactNode }

/** A list of versions with one selected (a template's versions, an assessment's versions); each is a
 *  button that selects it, so the list is reachable and operable by keyboard. */
export function VersionList({
  label,
  items,
  selected,
  onSelect,
}: {
  label: string
  items: VersionListItem[]
  selected: string | number | null
  onSelect: (key: string | number) => void
}) {
  return (
    <ul aria-label={label} className="m-0 flex list-none flex-col gap-1.5 p-0">
      {items.map((item) => (
        <li key={item.key}>
          <button
            type="button"
            aria-current={item.key === selected ? 'true' : undefined}
            onClick={() => onSelect(item.key)}
            className="flex w-full cursor-pointer flex-col items-start gap-0.5 rounded-control border border-line bg-card px-3 py-2 text-left text-[13.5px] text-text transition-colors hover:bg-bg aria-[current=true]:border-accent aria-[current=true]:bg-accent-soft"
          >
            <span className="flex w-full flex-wrap items-center justify-between gap-2">
              <b>{item.title}</b>
              {item.badge ? <span className="text-[12px] font-semibold text-accent-dark">{item.badge}</span> : null}
            </span>
            {item.sub ? <span className="text-[12px] text-muted">{item.sub}</span> : null}
          </button>
        </li>
      ))}
    </ul>
  )
}
