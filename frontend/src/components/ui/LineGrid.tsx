import type { ReactNode } from 'react'
import { Button } from './Button'
import { tableClass, TableScroll, tdClass, thClass } from './DataTable'

/** ``width`` is a minimum width class for the column (layout only, e.g. ``min-w-[160px]``). */
export type LineGridColumn = { key: string; header: ReactNode; align?: 'left' | 'right'; width?: string }

const ALIGN = { left: 'text-left', right: 'text-right' }

/**
 * An editable grid of rows (the lines of a supplier invoice). The screen renders each cell's control with its
 * own label ("Quantity, line 2"); the grid adds the header, the remove button of each row, the add button and
 * the minimum number of rows. ``onActiveRow`` tells the screen which row the user is working in.
 */
export function LineGrid<T>({
  label,
  columns,
  rows,
  rowKey,
  cell,
  onAdd,
  onRemove,
  removeLabel,
  addLabel = 'Add line',
  minRows = 1,
  onActiveRow,
}: {
  /** Accessible name of the table. */
  label: string
  columns: LineGridColumn[]
  rows: T[]
  rowKey: (row: T, index: number) => string | number
  cell: (row: T, index: number, column: string) => ReactNode
  onAdd: () => void
  onRemove: (index: number) => void
  removeLabel: (index: number) => string
  addLabel?: string
  minRows?: number
  onActiveRow?: (index: number) => void
}) {
  return (
    <div>
      <TableScroll>
        <table aria-label={label} className={tableClass}>
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c.key} scope="col" className={`${thClass} ${ALIGN[c.align ?? 'left']} ${c.width ?? ''}`}>
                  {c.header}
                </th>
              ))}
              <th scope="col" aria-label="Remove" className={thClass} />
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={rowKey(row, i)} onFocusCapture={() => onActiveRow?.(i)} className="[&:last-child>td]:border-b-0">
                {columns.map((c) => (
                  <td key={c.key} className={`${tdClass} ${ALIGN[c.align ?? 'left']}`}>
                    {cell(row, i, c.key)}
                  </td>
                ))}
                <td className={`${tdClass} text-right`}>
                  <Button size="sm" variant="ghost" icon="x" aria-label={removeLabel(i)} disabled={rows.length <= minRows} onClick={() => onRemove(i)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
      <div className="flex justify-start border-t border-line-soft px-3.5 py-3">
        <Button size="sm" icon="plus" onClick={onAdd}>
          {addLabel}
        </Button>
      </div>
    </div>
  )
}
