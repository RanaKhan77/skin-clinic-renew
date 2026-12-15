import type { ReactNode } from 'react'
import { Button } from './Button'
import { Icon, type IconName } from './Icon'
import { Spinner } from './Spinner'

// Every data view shows one of these while it is not showing data (REQ-NFR-001, TR-FE-05).

export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <output aria-live="polite" className="flex items-center justify-center gap-2.5 px-3 py-[22px] text-muted">
      <Spinner className="h-5 w-5 text-accent" />
      <span>{label}</span>
    </output>
  )
}

export function EmptyState({
  title,
  children,
  icon = 'list',
  action,
}: {
  title: string
  children?: ReactNode
  icon?: IconName
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center px-3 py-[22px] text-center text-muted">
      <Icon name={icon} className="mb-1.5 h-9 w-9 text-[#9fb3b0]" />
      <b className="mb-0.5 block text-text">{title}</b>
      {children ? <span className="text-[12.5px]">{children}</span> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  )
}

export function ErrorState({
  title = 'This could not be loaded',
  message,
  onRetry,
}: {
  title?: string
  message?: string
  onRetry?: () => void
}) {
  return (
    <div role="alert" className="flex flex-col items-center px-3 py-[22px] text-center text-muted">
      <Icon name="alert" className="mb-1.5 h-9 w-9 text-rose" />
      <b className="mb-0.5 block text-text">{title}</b>
      {message ? <span className="text-[12.5px]">{message}</span> : null}
      {onRetry ? (
        <Button size="sm" className="mt-3" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  )
}
