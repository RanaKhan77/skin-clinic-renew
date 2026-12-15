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

export function CardFoot({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-wrap justify-end gap-2 border-t border-line-soft px-[18px] py-3">{children}</div>
  )
}
