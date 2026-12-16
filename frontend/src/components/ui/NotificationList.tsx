import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Button } from './Button'

export type NotificationItem = {
  id: number
  title: string
  kind_label: string
  link: string | null
  created_at: string
  is_read: boolean
}

/**
 * The bell's list (prototype .pop): unread lines on the soft accent, each with its time, a link to
 * the record and a Mark read button. ``state`` replaces the list while it loads or fails, or when
 * it is empty. The panel's place on the screen is set by the bell.
 */
export function NotificationList({
  items,
  state,
  unread,
  onRead,
  onReadAll,
  onOpen,
  busyAll = false,
  when,
}: {
  items: NotificationItem[]
  state?: ReactNode
  unread: number
  onRead: (item: NotificationItem) => void
  onReadAll: () => void
  onOpen: (item: NotificationItem) => void
  busyAll?: boolean
  /** How a time is shown. */
  when: (iso: string) => string
}) {
  return (
    <div className="w-[340px] max-w-[calc(100vw-24px)] rounded-[12px] border border-line bg-card p-2 text-text shadow-pop">
      <div className="flex items-center justify-between gap-2 px-2.5 pt-1 pb-2">
        <h2 className="text-[14px]">Notifications</h2>
        {unread > 0 ? (
          <Button size="sm" variant="ghost" busy={busyAll} onClick={onReadAll}>
            Mark all read
          </Button>
        ) : null}
      </div>
      {state ?? (
        <ul className="m-0 flex max-h-[360px] list-none flex-col gap-0.5 overflow-y-auto p-0">
          {items.map((n) => (
            <li key={n.id} className={`rounded-lg px-2.5 py-2 text-[13px] ${n.is_read ? '' : 'bg-accent-soft'}`}>
              <span className="block">{n.title}</span>
              <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[11.5px] text-faint">
                {n.is_read ? null : <span className="sr-only">Unread</span>}
                <span>{n.kind_label}</span>
                <span aria-hidden="true">·</span>
                <span>{when(n.created_at)}</span>
                <span className="ml-auto flex items-center gap-1">
                  {n.link ? (
                    <Link
                      to={n.link}
                      aria-label={`Open: ${n.title}`}
                      onClick={() => onOpen(n)}
                      className="rounded-control px-1.5 py-1 font-semibold text-accent-dark no-underline hover:bg-bg"
                    >
                      Open
                    </Link>
                  ) : null}
                  {n.is_read ? null : (
                    <button
                      type="button"
                      aria-label={`Mark read: ${n.title}`}
                      onClick={() => onRead(n)}
                      className="cursor-pointer rounded-control border-0 bg-transparent px-1.5 py-1 text-[11.5px] font-medium text-accent-dark hover:bg-bg"
                    >
                      Mark read
                    </button>
                  )}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** The bell button's count (prototype .bell .dot). */
export function CountDot({ count }: { count: number }) {
  if (count <= 0) return null
  return (
    <span
      aria-hidden="true"
      className="absolute -top-1 -right-1 grid h-[17px] min-w-[17px] place-items-center rounded-[9px] bg-rose px-1 text-[11px] leading-none font-bold text-white"
    >
      {count > 99 ? '99+' : count}
    </span>
  )
}
