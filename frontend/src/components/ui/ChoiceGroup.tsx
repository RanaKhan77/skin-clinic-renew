import type { ReactNode } from 'react'

/** A labelled group of choices (checkbox chips): a fieldset whose legend names the group, with an
 *  error tied below it, laid out like a form field. */
export function ChoiceGroup({
  legend,
  error,
  className = '',
  children,
}: {
  legend: string
  error?: string
  className?: string
  children: ReactNode
}) {
  return (
    <fieldset className={`m-0 flex min-w-0 flex-col gap-[5px] border-0 p-0 ${className}`} aria-invalid={error ? true : undefined}>
      <legend className="mb-[5px] p-0 text-[13px] font-medium text-label">{legend}</legend>
      <div className="flex flex-wrap gap-1.5">{children}</div>
      {error ? (
        <span role="alert" className="text-[12.5px] font-medium text-rose">
          {error}
        </span>
      ) : null}
    </fieldset>
  )
}
