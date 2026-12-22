import type { ReactNode } from 'react'
import { rupees } from '../../lib/money'
import { AmountList, AmountRow } from './Detail'

/** The amounts of a bill as the server worked them out: money lines, the round-off when it is not zero, the total and
 *  the amount in words. It shows the text it is given and adds nothing up. */
export function TotalsBox({
  label,
  rows,
  roundOff,
  total,
  totalLabel = 'Total',
  words,
  children,
}: {
  label: string
  rows: { label: ReactNode; amount: string | null; note?: ReactNode }[]
  roundOff?: string | null
  total: string
  totalLabel?: string
  words?: string | null
  children?: ReactNode
}) {
  const showRound = roundOff !== null && roundOff !== undefined && /[1-9]/.test(roundOff)
  return (
    <fieldset aria-label={label} className="m-0 min-w-0 rounded-control border border-line-soft bg-bg px-3.5 py-3">
      <AmountList>
        {rows.map((r, i) => (
          <AmountRow key={i} label={r.label} note={r.note}>
            {rupees(r.amount)}
          </AmountRow>
        ))}
        {showRound ? <AmountRow label="Round-off">{rupees(roundOff)}</AmountRow> : null}
        <AmountRow label={totalLabel}>
          <b>{rupees(total)}</b>
        </AmountRow>
      </AmountList>
      {words ? <p className="m-0 mt-2 text-[12.5px] text-muted">{words}</p> : null}
      {children}
    </fieldset>
  )
}
