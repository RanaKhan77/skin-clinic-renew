import { Link } from 'react-router'

export type SideListItem = { key: string; label: string; count?: number | string; to: string }
export type SideListGroup = { title: string; items: SideListItem[] }

/**
 * The prototype's left-hand list of a split page (master-list): links in groups, each with a faint
 * count, the current one tinted. Each entry is an address, so it can be opened or shared directly.
 */
export function SideList({ label, groups, current }: { label: string; groups: SideListGroup[]; current: string }) {
  return (
    <nav aria-label={label} className="flex flex-col gap-3">
      {groups.map((g) => (
        <div key={g.title} className="flex flex-col gap-0.5">
          {g.title ? <span className="px-3 pb-1 text-[11.5px] font-semibold tracking-[.04em] text-faint uppercase">{g.title}</span> : null}
          {g.items.map((item) => (
            <Link
              key={item.key}
              to={item.to}
              aria-current={item.key === current ? 'page' : undefined}
              className="flex items-center justify-between gap-2 rounded-[8px] px-3 py-2 text-[13.5px] text-grey no-underline hover:bg-bg aria-[current=page]:bg-accent-soft aria-[current=page]:font-semibold aria-[current=page]:text-accent-dark"
            >
              <span className="min-w-0">{item.label}</span>
              {item.count !== undefined ? <span className="text-faint">{item.count}</span> : null}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  )
}
