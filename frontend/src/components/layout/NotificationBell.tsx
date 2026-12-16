import { useEffect, useId, useRef, useState } from 'react'
import { formatDateTime } from '../../lib/format'
import { Button } from '../ui/Button'
import { Icon } from '../ui/Icon'
import { CountDot, NotificationList } from '../ui/NotificationList'
import { EmptyState, ErrorState, LoadingState } from '../ui/States'
import { useMarkRead, useNotificationList, useUnread } from './notificationsApi'

// Top bar › Bell (F-21-T01; REQ-NTF-001; prototype bell). The count comes from the server every
// poll_seconds; the list loads when it opens. Escape or a click outside closes it, and focus goes
// back to the bell. Hidden while the organisation's switch notifications.in_app_enabled is off.
export function NotificationBell() {
  const unread = useUnread()
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const panelId = useId()

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setOpen(false)
      button.current?.focus()
    }
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDown)
    }
  }, [open])

  if (unread.data?.enabled === false) return null
  const count = unread.data?.unread
  return (
    <div ref={box} className="relative flex-none">
      <Button
        ref={button}
        size="sm"
        variant="ghost"
        className="relative"
        aria-label={count === undefined ? 'Notifications' : `Notifications, ${count} unread`}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((v) => !v)}
      >
        <Icon name="bell" />
        <CountDot count={count ?? 0} />
      </Button>
      {open ? (
        <section id={panelId} aria-label="Notifications" className="absolute top-11 right-0 z-40">
          <BellList onClose={() => setOpen(false)} />
        </section>
      ) : null}
    </div>
  )
}

function BellList({ onClose }: { onClose: () => void }) {
  const list = useNotificationList()
  const { one, all } = useMarkRead()
  const items = list.data?.items ?? []
  const state = list.isPending ? (
    <LoadingState label="Loading notifications…" />
  ) : list.isError ? (
    <ErrorState message={list.error.message} onRetry={() => void list.refetch()} />
  ) : items.length === 0 ? (
    <EmptyState title="No notifications" icon="bell">
      Work that arrives for you shows here.
    </EmptyState>
  ) : undefined
  return (
    <NotificationList
      items={items}
      state={state}
      unread={list.data?.unread ?? 0}
      busyAll={all.isPending}
      onRead={(n) => one.mutate(n.id)}
      onReadAll={() => all.mutate()}
      onOpen={(n) => {
        if (!n.is_read) one.mutate(n.id)
        onClose()
      }}
      when={formatDateTime}
    />
  )
}
