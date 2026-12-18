/* oxlint-disable jsx-a11y/no-noninteractive-element-to-interactive-role -- a table of cells that open, moved with the arrow keys, is the ARIA grid pattern (inv#13) */
import { useState, type KeyboardEvent, type ReactNode } from 'react'
import { Avatar, type Tone } from './Misc'

// The prototype's day calendar (.cal): one column per doctor, one row per slot time. The grid only
// lays out what the screen gives it; it knows nothing of appointments (the screen decides what a
// cell is). Keyboard: one tab stop; the arrow keys move between cells that can be opened, Home and
// End to the first and last of the row; Enter opens. Every cell has an accessible name (inv#13).

export type DayGridRow = { key: string; label: string }
export type DayGridColumn = { key: string | number; title: string }
export type DayGridCell = {
  key: string | number
  /** ``free`` (a slot to book), ``booked`` (an appointment), ``blocked`` (holiday, leave) or ``past``. */
  kind: 'free' | 'booked' | 'blocked' | 'past'
  /** Accessible name of the cell. */
  label: string
  /** Colour of a booked cell (one meaning per colour: the status). */
  tone?: Tone
  children?: ReactNode
  /** Opens the cell. A cell without it is shown but is not a button. */
  onSelect?: () => void
}

const BOOKED: Record<Tone, string> = {
  teal: 'border-accent bg-accent-soft text-[#0b4a44]',
  amber: 'border-[#d18b2c] bg-amber-bg text-[#5c3a0b]',
  blue: 'border-[#4a7bd0] bg-blue-bg text-[#173e7a]',
  rose: 'border-rose bg-rose-bg text-rose',
  green: 'border-green bg-green-bg text-green',
  grey: 'border-grey bg-grey-bg text-grey',
}
const ITEM = 'block w-full rounded-lg px-2 py-1.5 text-left text-[12px] leading-snug'
const FREE_BUTTON =
  'grid min-h-[44px] w-full flex-1 cursor-pointer place-items-center rounded-lg border border-dashed border-control bg-transparent text-[12px] text-faint hover:border-accent hover:text-accent-dark'
const QUIET: Record<DayGridCell['kind'], string> = {
  free: 'grid min-h-[44px] flex-1 place-items-center border border-dashed border-control text-faint',
  booked: 'border-l-[3px]',
  blocked: 'grid min-h-[44px] flex-1 place-items-center bg-grey-bg text-grey',
  past: 'grid min-h-[44px] flex-1 place-items-center bg-bg text-faint opacity-70',
}

type Pos = [number, number]
const keyOf = (r: number, c: number) => `${r}:${c}`

export function DayGrid({
  label,
  columns,
  rows,
  cells,
}: {
  label: string
  columns: DayGridColumn[]
  rows: DayGridRow[]
  cells: (row: DayGridRow, column: DayGridColumn) => DayGridCell[]
}) {
  const matrix = rows.map((row) => columns.map((column) => cells(row, column)))
  const opens = (r: number, c: number) => (matrix[r]?.[c] ?? []).some((cell) => cell.onSelect)
  const [active, setActive] = useState<string | null>(null)

  // The one tab stop: the cell that last had focus, else the first cell that can be opened.
  let firstStop: string | null = null
  for (let r = 0; r < rows.length && firstStop === null; r++) {
    const c = columns.findIndex((_, j) => opens(r, j))
    if (c >= 0) firstStop = keyOf(r, c)
  }
  const [activeR, activeC] = (active ?? '').split(':').map(Number)
  const stop = active !== null && opens(activeR ?? -1, activeC ?? -1) ? active : firstStop

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const holder = (e.target as HTMLElement).closest<HTMLElement>('[data-pos]')
    if (!holder?.dataset.pos) return
    const [r, c] = holder.dataset.pos.split(':').map(Number) as Pos
    const vertical = (step: 1 | -1): Pos | null => {
      for (let i = r + step; i >= 0 && i < rows.length; i += step) if (opens(i, c)) return [i, c]
      return null
    }
    // Sideways: the next column that holds a cell to open, at the row nearest to this one.
    const sideways = (step: 1 | -1): Pos | null => {
      for (let j = c + step; j >= 0 && j < columns.length; j += step) {
        const open = rows.map((_, i) => i).filter((i) => opens(i, j))
        if (open.length > 0) return [open.reduce((best, i) => (Math.abs(i - r) < Math.abs(best - r) ? i : best)), j]
      }
      return null
    }
    const edge = (step: 1 | -1): Pos | null => {
      const open = columns.map((_, j) => j).filter((j) => opens(r, j))
      const j = step === 1 ? open[open.length - 1] : open[0]
      return j === undefined ? null : [r, j]
    }
    const move: Record<string, () => Pos | null> = {
      ArrowDown: () => vertical(1),
      ArrowUp: () => vertical(-1),
      ArrowRight: () => sideways(1),
      ArrowLeft: () => sideways(-1),
      Home: () => edge(-1),
      End: () => edge(1),
    }
    const go = move[e.key]
    if (!go) return
    e.preventDefault()
    const target = go()
    if (target) e.currentTarget.querySelector<HTMLElement>(`[data-pos="${keyOf(...target)}"] button`)?.focus()
  }

  return (
    <div className="overflow-x-auto">
      <table
        role="grid"
        aria-label={label}
        aria-rowcount={rows.length + 1}
        aria-colcount={columns.length + 1}
        tabIndex={-1}
        onKeyDown={onKeyDown}
        onFocus={(e) => {
          const pos = (e.target as HTMLElement).closest<HTMLElement>('[data-pos]')?.dataset.pos
          if (pos) setActive(pos)
        }}
        className="w-full min-w-max border-collapse"
      >
        <thead>
          <tr>
            <th scope="col" className="w-[72px] border-b border-line">
              <span className="sr-only">Time</span>
            </th>
            {columns.map((column) => (
              <th key={column.key} scope="col" className="min-w-[200px] border-b border-line p-2.5 text-left text-[13px] font-semibold">
                <div className="flex items-center gap-2">
                  <Avatar name={column.title} />
                  {column.title}
                </div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={row.key}>
              <th scope="row" className="h-14 border-t border-line-soft px-2 py-1 text-left align-top text-[12px] font-normal text-faint">
                {row.label}
              </th>
              {columns.map((column, c) => (
                <td key={column.key} data-pos={keyOf(r, c)} className="h-14 border-t border-l border-line-soft p-[3px] align-top">
                  <div className="flex h-full min-h-[50px] flex-col gap-[3px]">
                    {(matrix[r]?.[c] ?? []).map((cell) =>
                      cell.onSelect ? (
                        <button
                          key={cell.key}
                          type="button"
                          aria-label={cell.label}
                          tabIndex={stop === keyOf(r, c) ? 0 : -1}
                          onClick={cell.onSelect}
                          className={cell.kind === 'booked' ? `${ITEM} cursor-pointer border-l-[3px] ${BOOKED[cell.tone ?? 'teal']}` : FREE_BUTTON}
                        >
                          {cell.children}
                        </button>
                      ) : (
                        <fieldset
                          key={cell.key}
                          aria-label={cell.label}
                          className={`m-0 min-w-0 border-0 ${ITEM} ${QUIET[cell.kind]} ${cell.kind === 'booked' ? BOOKED[cell.tone ?? 'teal'] : ''}`}
                        >
                          {cell.children}
                        </fieldset>
                      ),
                    )}
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
