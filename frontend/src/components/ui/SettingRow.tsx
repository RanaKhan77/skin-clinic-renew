import type { ReactNode } from 'react'

const WIDTH = { switch: 'md:w-auto md:items-end', sm: 'md:w-[130px]', md: 'md:w-[230px]', lg: 'md:w-[340px]' }

/**
 * One setting as the prototype's switch-row: the title (with an optional badge), a muted help line
 * and a faint line of facts (default, last change) on the left; the control on the right. A
 * ``stacked`` row puts the control under the text (long texts). Rows are separated by a soft line.
 */
export function SettingRow({
  label,
  help,
  badge,
  meta,
  children,
  stacked = false,
  size = 'md',
}: {
  label: ReactNode
  help?: ReactNode
  /** "Later stage", "Set by the server installation". */
  badge?: ReactNode
  /** Default and last change. */
  meta?: ReactNode
  /** The control, or the value as text when it cannot be changed. */
  children?: ReactNode
  stacked?: boolean
  size?: keyof typeof WIDTH
}) {
  return (
    <div
      data-setting-row=""
      className={`flex flex-col gap-3 border-b border-line-soft py-3 last:border-b-0 ${stacked ? '' : 'md:flex-row md:items-center md:justify-between md:gap-4'}`}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <b>{label}</b>
          {badge}
        </div>
        {help ? <div className="text-[12.5px] text-muted">{help}</div> : null}
        {meta ? <div className="mt-0.5 text-[12px] text-faint">{meta}</div> : null}
      </div>
      {children ? (
        <div className={`flex w-full flex-none flex-col gap-1.5 ${stacked ? '' : WIDTH[size]}`}>{children}</div>
      ) : null}
    </div>
  )
}

/** A value shown as text in place of a control (it cannot be changed here), aligned as the controls. */
export function SettingText({ children }: { children: ReactNode }) {
  return <span className="block w-full font-medium md:text-right">{children}</span>
}
