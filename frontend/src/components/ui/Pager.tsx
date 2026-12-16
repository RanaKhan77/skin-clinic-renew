import { Button } from './Button'

/** Previous and next page under a paged list, with the position and the number of entries. */
export function Pager({
  page,
  pageSize,
  total,
  onPage,
  unit = ['entry', 'entries'],
}: {
  page: number
  pageSize: number
  total: number
  onPage: (page: number) => void
  /** Singular and plural, e.g. ['entry', 'entries']. */
  unit?: [string, string]
}) {
  const pages = Math.max(1, Math.ceil(total / Math.max(1, pageSize)))
  return (
    <nav aria-label="Pages" className="flex flex-wrap items-center justify-end gap-2.5 border-t border-line-soft px-4 py-3">
      <span aria-live="polite" className="mr-auto text-[12.5px] text-faint">
        Page {page} of {pages} · {total} {total === 1 ? unit[0] : unit[1]}
      </span>
      <Button size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous page
      </Button>
      <Button size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next page
      </Button>
    </nav>
  )
}
