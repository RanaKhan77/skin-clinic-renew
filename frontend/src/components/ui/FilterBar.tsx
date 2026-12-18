import { useId } from 'react'
import { Icon } from './Icon'
import { controlClass } from './TextField'

/** ``count`` is left out where the screen does not know it (a list the server pages). */
export type FilterChip = { value: string; label: string; count?: number }

/**
 * The prototype's list bar (dirBar): a search box, filter chips with counts, and the number of
 * rows shown. The screen owns the search text and the chosen chip and filters its own rows
 * (matchesSearch in lib/search.ts).
 */
export function FilterBar({
  searchLabel,
  search,
  onSearch,
  chips = [],
  filter = 'all',
  onFilter,
  shown,
  unit,
}: {
  /** Also the placeholder. */
  searchLabel: string
  search: string
  onSearch: (value: string) => void
  chips?: FilterChip[]
  filter?: string
  onFilter?: (value: string) => void
  /** Rows shown after search and filter. */
  shown: number
  /** Singular and plural, e.g. ['user', 'users']. */
  unit: [string, string]
}) {
  const id = useId()
  return (
    <div className="flex flex-wrap items-center gap-x-3.5 gap-y-2.5 border-b border-line-soft px-4 py-3">
      <div className="relative min-w-0 flex-[1_1_220px] md:max-w-[340px]">
        <Icon name="search" className="pointer-events-none absolute top-[11px] left-3 h-[18px] w-[18px] text-faint" />
        <label htmlFor={id} className="sr-only">
          {searchLabel}
        </label>
        <input
          id={id}
          type="search"
          value={search}
          placeholder={searchLabel}
          autoComplete="off"
          onChange={(e) => onSearch(e.target.value)}
          className={`${controlClass} pl-[38px]`}
        />
      </div>
      {chips.length > 1 ? (
        <fieldset className="m-0 flex min-w-0 flex-wrap gap-1.5 border-0 p-0">
          <legend className="sr-only">Filter</legend>
          {chips.map((c) => (
            <button
              key={c.value}
              type="button"
              aria-pressed={filter === c.value}
              onClick={() => onFilter?.(c.value)}
              className="h-[34px] cursor-pointer rounded-full border border-line bg-card px-3.5 text-[13px] font-medium text-grey aria-pressed:border-transparent aria-pressed:bg-accent-soft aria-pressed:font-semibold aria-pressed:text-accent-dark"
            >
              {c.label}{' '}
              {c.count === undefined ? null : <span className="ml-0.5 font-medium text-faint">{c.count}</span>}
            </button>
          ))}
        </fieldset>
      ) : null}
      <span aria-live="polite" className="ml-auto text-[12.5px] whitespace-nowrap text-faint">
        {shown} {shown === 1 ? unit[0] : unit[1]}
      </span>
    </div>
  )
}
