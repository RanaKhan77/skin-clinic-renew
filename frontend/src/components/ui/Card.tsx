import type { HTMLAttributes, ReactNode } from 'react'

export function Card({ className = '', children, ...rest }: HTMLAttributes<HTMLElement>) {
  return (
    <section className={`rounded-card border border-line bg-card shadow-card ${className}`} {...rest}>
      {children}
    </section>
  )
}

export function CardHead({ title, actions, id }: { title: ReactNode; actions?: ReactNode; id?: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-line-soft px-[18px] py-3.5">
      <h2 id={id}>{title}</h2>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}

export function CardBody({ className = '', children }: { className?: string; children: ReactNode }) {
  return <div className={`p-[18px] ${className}`}>{children}</div>
}

/** A bordered area without the card's fill and shadow: a list inside a dialog (departments). */
export function Panel({ children }: { children: ReactNode }) {
  return <div className="rounded-card border border-line">{children}</div>
}

/** The tinted welcome band at the top of a home screen: a heading and a muted line. */
export function Banner({ title, description }: { title: ReactNode; description?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-card bg-accent-soft px-[22px] py-5">
      <div>
        <h1 className="text-accent-dark">{title}</h1>
        {description ? <p className="mt-1 mb-0 text-muted">{description}</p> : null}
      </div>
    </div>
  )
}

export function CardFoot({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-wrap justify-end gap-2 border-t border-line-soft px-[18px] py-3">{children}</div>
  )
}
