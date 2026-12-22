import type { ReactNode } from 'react'
import { Link } from 'react-router'

/** ``count`` is the number of entries of the list the tab opens, shown after its label. */
export type TabItem = { key: string; label: ReactNode; to: string; count?: number }

/** The prototype's sub-navigation (subnav): links in a row under the page header, the current one
 *  underlined in the accent. Each tab is an address, so a tab can be opened or shared directly. */
export function Tabs({ label, items, current }: { label: string; items: TabItem[]; current: string }) {
  return (
    <nav aria-label={label} className="flex gap-1 overflow-x-auto border-b border-line">
      {items.map((item) => (
        <Link
          key={item.key}
          to={item.to}
          aria-current={item.key === current ? 'page' : undefined}
          className="-mb-px border-b-2 border-transparent px-3.5 py-2.5 font-medium whitespace-nowrap text-muted no-underline transition-colors hover:text-text aria-[current=page]:border-accent aria-[current=page]:font-semibold aria-[current=page]:text-accent-dark"
        >
          {item.label}
          {item.count === undefined ? null : (
            <>
              {' '}
              <span className="ml-0.5 font-medium text-faint">{item.count}</span>
            </>
          )}
        </Link>
      ))}
    </nav>
  )
}
