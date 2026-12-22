import { Fragment, type ReactNode } from 'react'

export type Column<T> = {
  key: string
  header: ReactNode
  cell: (row: T) => ReactNode
  align?: 'left' | 'right' | 'center'
  /** Header shown to screen readers only (an actions column). */
  hideHeader?: boolean
}

const ALIGN = { left: 'text-left', right: 'text-right', center: 'text-center' }

/** Cell classes of the prototype's table (table.t), for tables with their own layout (the matrix). */
export const tableClass = 'w-full border-collapse text-[13.5px]'
export const thClass =
  'border-b border-line bg-table-head px-3.5 py-2.5 text-[12px] font-semibold whitespace-nowrap text-muted'
export const tdClass = 'border-b border-line-soft px-3.5 py-[11px] align-middle'
/** The prototype's row highlight under the pointer. */
const rowHoverClass = 'hover:bg-row-hover'

/**
 * The prototype's list table. It scrolls sideways inside its card on narrow screens, so the page
 * itself never does. ``empty`` is shown as one row when there are no rows (after a filter).
 */
export function DataTable<T>({
  label,
  columns,
  rows,
  rowKey,
  muted,
  empty,
  detail,
}: {
  /** Accessible name of the table. */
  label: string
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
  /** Rows shown greyed (inactive, blocked). */
  muted?: (row: T) => boolean
  empty?: ReactNode
  /** A full-width line under a row (values of an activity row), or null for none. */
  detail?: (row: T) => ReactNode
}) {
  return (
    <TableScroll>
      <table aria-label={label} className={tableClass}>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`${thClass} ${ALIGN[c.align ?? 'left']}`}>
                {c.hideHeader ? <span className="sr-only">{c.header}</span> : c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const more = detail?.(row)
            return (
              <Fragment key={rowKey(row)}>
                <tr className={`${rowHoverClass} [&:last-child>td]:border-b-0 ${muted?.(row) ? 'text-faint' : ''}`}>
                  {columns.map((c) => (
                    <td key={c.key} className={`${tdClass} ${ALIGN[c.align ?? 'left']}`}>
                      {c.cell(row)}
                    </td>
                  ))}
                </tr>
                {more ? (
                  <tr className="[&:last-child>td]:border-b-0">
                    <td colSpan={columns.length} className={`${tdClass} bg-bg`}>
                      {more}
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            )
          })}
          {rows.length === 0 && empty ? (
            <tr>
              <td colSpan={columns.length}>{empty}</td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </TableScroll>
  )
}

/** Sideways scrolling for a wide table inside its card. ``relative`` keeps screen-reader-only text
 *  in the cells inside the scroll area, so it never widens the page. */
export function TableScroll({ children }: { children: ReactNode }) {
  return <div className="relative overflow-x-auto">{children}</div>
}

/** First cell of a row: a bold name with a muted line under it. */
export function NameCell({ name, sub, lead }: { name: ReactNode; sub?: ReactNode; lead?: ReactNode }) {
  return (
    <div className="flex min-w-[150px] items-center gap-2.5">
      {lead}
      <div className="min-w-0">
        <span className="font-semibold">{name}</span>
        {sub ? <div className="text-[12px] text-muted">{sub}</div> : null}
      </div>
    </div>
  )
}

/** A plain cell text with a faint line under it (a code, a note). ``narrow`` drops the minimum
 *  width, for short values in a table with many columns (a rate with its tax, a duration). */
export function SubText({ text, sub, narrow = false }: { text: ReactNode; sub?: ReactNode; narrow?: boolean }) {
  return (
    <div className={narrow ? 'whitespace-nowrap' : 'min-w-[180px]'}>
      {text}
      {sub ? <div className="text-[12px] text-faint">{sub}</div> : null}
    </div>
  )
}

/** A body row of a table with its own layout (the matrix), highlighted under the pointer as in
 *  the list table. */
export function HoverRow({ children }: { children: ReactNode }) {
  return <tr className={rowHoverClass}>{children}</tr>
}

/** A row that heads a group of rows (a module in a permission grid). */
export function GroupRow({ title, span }: { title: ReactNode; span: number }) {
  return (
    <tr>
      <th
        scope="rowgroup"
        colSpan={span}
        className={`${tdClass} bg-bg text-left text-[12px] font-semibold tracking-[.04em] text-muted uppercase`}
      >
        {title}
      </th>
    </tr>
  )
}

/** A read-only yes / no cell, as the prototype's matrix: a green tick or a faint dash. */
export function GrantMark({ on }: { on: boolean }) {
  return on ? (
    <span className="font-bold text-green">
      <span aria-hidden="true">✓</span>
      <span className="sr-only">Granted</span>
    </span>
  ) : (
    <span className="text-faint">
      <span aria-hidden="true">—</span>
      <span className="sr-only">Not granted</span>
    </span>
  )
}

/** Row action buttons, right-aligned and kept on one line. ``wrap`` lets them stack when the table has no
 *  room for the line, so a wide table does not hide a button behind its sideways scroll. */
export function RowActions({ children, wrap = false }: { children: ReactNode; wrap?: boolean }) {
  return <div className={`flex items-center justify-end gap-1.5 whitespace-nowrap ${wrap ? 'flex-wrap' : ''}`}>{children}</div>
}
