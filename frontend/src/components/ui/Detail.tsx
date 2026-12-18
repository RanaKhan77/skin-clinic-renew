import type { ReactNode } from 'react'

// Labelled values for a record's details, amounts for charges, and the box that holds them. The
// screens use these and set no look of their own.

/** A grid of labelled values (``Detail``). */
export function DetailList({ children }: { children: ReactNode }) {
  return <dl className="m-0 grid gap-x-6 gap-y-2.5 md:grid-cols-2">{children}</dl>
}

/** A muted label with its value under it; an empty value reads as a dash. ``wide`` spans both columns. */
export function Detail({ label, children, wide = false }: { label: ReactNode; children?: ReactNode; wide?: boolean }) {
  return (
    <div className={wide ? 'md:col-span-2' : undefined}>
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="m-0 whitespace-pre-line">{children || <span className="text-faint">—</span>}</dd>
    </div>
  )
}

/** Rows of a label and an amount on the right (``AmountRow``). */
export function AmountList({ children }: { children: ReactNode }) {
  return <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1">{children}</dl>
}

/** One charge: its label, a short note beside the label (a waived fee), and the amount. */
export function AmountRow({ label, note, children }: { label: ReactNode; note?: ReactNode; children: ReactNode }) {
  return (
    <>
      <dt className="text-muted">
        {label}
        {note ? <span className="ml-2 text-[12px] text-faint">{note}</span> : null}
      </dt>
      <dd className="m-0 text-right font-semibold">{children}</dd>
    </>
  )
}

/** A quiet bordered box that sums up a few values (the charges due); named for screen readers. */
export function SummaryBox({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset aria-label={label} className="m-0 min-w-0 rounded-control border border-line-soft bg-bg px-3.5 py-3">
      {children}
    </fieldset>
  )
}
