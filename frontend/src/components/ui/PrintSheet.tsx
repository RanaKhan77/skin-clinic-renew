import type { ReactNode } from 'react'

export type PaperSize = 'A4' | 'A5'

/**
 * A page of paper on screen, printed through the browser (the OP slip; F-11's PDF engine replaces
 * it later). On screen it is a bordered sheet at the width of its paper size; when the browser
 * prints, theme.css hides everything except the sheets, so the page around it never reaches the
 * paper. ``paper`` comes from the print settings (Master PRD §10.1.1), never from the screen.
 */
export function PrintSheet({
  label,
  paper = 'A4',
  pageNumbers = false,
  children,
}: {
  label: string
  paper?: PaperSize | string
  /** Print the 'Page x of y' counter at the bottom right of every page (the case sheet). */
  pageNumbers?: boolean
  children: ReactNode
}) {
  return (
    <article
      aria-label={label}
      data-print-sheet=""
      data-paper={paper}
      data-page-numbers={pageNumbers ? '' : undefined}
      className="mx-auto w-full max-w-[210mm] rounded-card border border-line bg-card p-5 text-text data-[paper=A5]:max-w-[148mm]"
    >
      {children}
    </article>
  )
}

/** The top of a sheet: the clinic's name and lines, with a rule under them. */
export function SheetHeader({ children }: { children: ReactNode }) {
  return <header className="flex flex-col gap-0.5 border-b border-line pb-3">{children}</header>
}

/** A titled part of a sheet. */
export function SheetSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-3 flex flex-col gap-2">
      <h3>{title}</h3>
      {children}
    </section>
  )
}
