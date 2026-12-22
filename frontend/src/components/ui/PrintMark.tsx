import type { ReactNode } from 'react'

export type PrintMarkKind = 'duplicate' | 'cancelled' | 'reopened'

const WORD: Record<PrintMarkKind, string> = { duplicate: 'DUPLICATE', cancelled: 'CANCELLED', reopened: 'REOPENED' }

/**
 * The stamp on a printed bill: DUPLICATE on every copy after the first, CANCELLED on a cancelled bill (with its
 * reason and date as ``children``) and REOPENED on a day close that was reopened (REQ-PRT-005). It sits inside a
 * ``PrintSheet`` so it reaches the paper; the look is ``.print-mark`` in theme.css.
 */
export function PrintMark({ kind, children }: { kind: PrintMarkKind; children?: ReactNode }) {
  return (
    <div role="note" aria-label={WORD[kind]} data-print-mark={kind} className="print-mark">
      <b>{WORD[kind]}</b>
      {children ? <span>{children}</span> : null}
    </div>
  )
}
