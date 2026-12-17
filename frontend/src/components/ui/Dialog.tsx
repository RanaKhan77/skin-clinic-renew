import { useEffect, useId, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Button } from './Button'

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'

/**
 * The prototype's modal: a card over a dimmed page. Opening it moves focus to its first field
 * (else its main button); Tab stays inside; Escape or Close closes it and focus returns to the
 * control that opened it. The screen decides whether it is open by rendering it or not.
 */
export function Dialog({
  title,
  onClose,
  children,
  footer,
  wide = false,
  full = false,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
  /** Wider panel for forms with many choices (prototype: modal.wide). */
  wide?: boolean
  /** The widest panel, for a form that holds a table of editable rows (doctor timings). */
  full?: boolean
}) {
  const titleId = useId()
  const panel = useRef<HTMLDialogElement>(null)
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  })

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    const box = panel.current
    if (box) {
      const body = box.querySelector<HTMLElement>('[data-dialog-body]')
      const first =
        body?.querySelector<HTMLElement>('input:not([disabled]):not([readonly]),select:not([disabled]),textarea:not([disabled])') ??
        box.querySelector<HTMLElement>('[data-dialog-foot] button:not([disabled])') ??
        box.querySelector<HTMLElement>(FOCUSABLE)
      first?.focus()
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        closeRef.current()
        return
      }
      if (e.key !== 'Tab' || !panel.current) return
      const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)]
      if (items.length === 0) return
      const first = items[0]!
      const last = items[items.length - 1]!
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      if (opener && opener.isConnected) opener.focus()
    }
  }, [])

  return createPortal(
    <div className="fixed inset-0 z-[80] grid place-items-center bg-scrim p-3 md:p-4">
      <dialog
        ref={panel}
        open
        aria-modal="true"
        aria-labelledby={titleId}
        className={`static m-0 flex max-h-[90vh] w-full flex-col overflow-hidden rounded-card border-0 bg-card p-0 text-text shadow-dialog ${full ? 'max-w-[1200px]' : wide ? 'max-w-[860px]' : 'max-w-[520px]'}`}
      >
        <div className="flex items-center justify-between gap-2.5 border-b border-line-soft px-[18px] py-3.5">
          <h2 id={titleId}>{title}</h2>
          <Button size="sm" variant="ghost" icon="x" aria-label="Close" onClick={onClose} />
        </div>
        <div data-dialog-body className="min-h-0 overflow-y-auto p-[18px]">
          {children}
        </div>
        {footer ? (
          <div data-dialog-foot className="flex flex-wrap justify-end gap-2 border-t border-line-soft px-[18px] py-3">
            {footer}
          </div>
        ) : null}
      </dialog>
    </div>,
    document.body,
  )
}

/**
 * A modal that covers the whole screen on the page ground (the lock screen). It keeps keyboard
 * focus inside and blocks the page behind it; Escape does not close it. The page underneath
 * stays mounted, so typed work is kept.
 */
export function ScreenCover({ labelledBy, children }: { labelledBy: string; children: ReactNode }) {
  const cover = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = cover.current
    if (d && !d.open && typeof d.showModal === 'function') d.showModal()
  }, [])
  return (
    <dialog
      ref={cover}
      aria-labelledby={labelledBy}
      onCancel={(e) => e.preventDefault()}
      className="m-0 grid h-full max-h-none w-full max-w-none place-items-center bg-bg p-4 backdrop:bg-bg"
    >
      {children}
    </dialog>
  )
}
