import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Button } from './Button'
import { Dialog } from './Dialog'

const PanelCloseContext = createContext<(() => void) | null>(null)

// A panel that replaces another in the same moment (a loading view giving way to its form) does not slide in
// again: the closing one leaves the time, the opening one looks at it.
let lastPanelGone = -Infinity

/** The close button of a panel's footer (Cancel, Close, Done): it closes like Escape and the X do, so a
 *  panel with unsaved changes asks "Discard the changes?" first. */
export function PanelCancel({ children = 'Cancel' }: { children?: ReactNode }) {
  const requestClose = useContext(PanelCloseContext)
  return <Button onClick={() => requestClose?.()}>{children}</Button>
}

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'

/**
 * The window for an add or edit form (#108): a panel that opens from the right over a dimmed page.
 * Same props as Dialog, so moving a form is a small change. Opening it moves focus to its first
 * field (else its main button); Tab stays inside; Escape or Close closes it and focus returns to the
 * control that opened it. When the form reports unsaved changes (`dirty`), closing first asks
 * "Discard the changes?" in a small centred window. The body scrolls and the footer stays in view;
 * below 768 px the panel takes the full width. The screen decides whether it is open by rendering it
 * or not.
 */
export function SidePanel({
  title,
  onClose,
  children,
  footer,
  wide = false,
  full = false,
  dirty: dirtyProp,
  savedMark,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
  /** A wider panel for a form with many choices or a table of rows. */
  wide?: boolean
  /** The widest panel, for a form that holds a table of editable rows (doctor timings). */
  full?: boolean
  /** True while the form holds unsaved changes: closing then asks before it discards them. Left out, the
   *  panel counts a person's typing or choosing in its body as a change; pass false for a panel whose
   *  fields save by themselves. */
  dirty?: boolean
  /** A value that changes whenever the panel saves something by itself while it stays open: the typed-changes
   *  flag starts again from there. */
  savedMark?: unknown
}) {
  const titleId = useId()
  const panel = useRef<HTMLDialogElement>(null)
  const [asking, setAsking] = useState(false)
  const [touched, setTouched] = useState(false)
  const [seenMark, setSeenMark] = useState(savedMark)
  if (!Object.is(seenMark, savedMark)) {
    setSeenMark(savedMark)
    setTouched(false)
  }
  const dirty = dirtyProp ?? touched
  const live = useRef({ onClose, dirty, asking })
  useEffect(() => {
    live.current = { onClose, dirty, asking }
  })

  useLayoutEffect(() => {
    const box = panel.current
    const gap = performance.now() - lastPanelGone
    if (box && gap >= 0 && gap < 80) box.style.animation = 'none'
    return () => {
      lastPanelGone = performance.now()
    }
  }, [])

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    const box = panel.current
    if (box) {
      const body = box.querySelector<HTMLElement>('[data-panel-body]')
      const first =
        body?.querySelector<HTMLElement>('input:not([disabled]):not([readonly]),select:not([disabled]),textarea:not([disabled])') ??
        box.querySelector<HTMLElement>('[data-panel-foot] button:not([disabled])') ??
        box.querySelector<HTMLElement>(FOCUSABLE)
      first?.focus()
    }
    const onKey = (e: KeyboardEvent) => {
      // While the discard question is open it handles the keys itself, and so does any other window opened
      // over the panel.
      if (live.current.asking) return
      const over = (e.target as Element | null)?.closest?.('dialog')
      if (over && over !== panel.current) return
      if (e.key === 'Escape') {
        e.stopPropagation()
        if (live.current.dirty) setAsking(true)
        else live.current.onClose()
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

  const requestClose = () => {
    if (dirty) setAsking(true)
    else onClose()
  }

  return createPortal(
    <PanelCloseContext.Provider value={requestClose}>
    <div className="fixed inset-0 z-[80] flex justify-end bg-scrim">
      <dialog
        ref={panel}
        open
        aria-modal="true"
        aria-labelledby={titleId}
        data-side-panel="right"
        className={`side-panel static m-0 flex h-full max-h-none w-full max-w-none flex-col overflow-hidden border-0 bg-card p-0 text-text shadow-dialog md:rounded-l-card ${full ? 'md:w-[min(1200px,94vw)]' : wide ? 'md:w-[760px]' : 'md:w-[520px]'}`}
      >
        <div className="flex items-center justify-between gap-2.5 border-b border-line-soft px-[18px] py-3.5">
          <h2 id={titleId}>{title}</h2>
          <Button size="sm" variant="ghost" icon="x" aria-label="Close" onClick={requestClose} />
        </div>
        <div data-panel-body className="min-h-0 flex-1 overflow-y-auto p-[18px]" onInput={() => setTouched(true)}>
          {children}
        </div>
        {footer ? (
          <div data-panel-foot className="flex flex-wrap justify-end gap-2 border-t border-line-soft px-[18px] py-3">
            {footer}
          </div>
        ) : null}
      </dialog>
      {asking ? (
        <Dialog
          title="Discard the changes?"
          onClose={() => setAsking(false)}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Keep editing</Button>
              <Button variant="danger" onClick={onClose}>
                Discard
              </Button>
            </>
          }
        >
          <p className="m-0 text-muted">What you typed in this form has not been saved.</p>
        </Dialog>
      ) : null}
    </div>
    </PanelCloseContext.Provider>,
    document.body,
  )
}
