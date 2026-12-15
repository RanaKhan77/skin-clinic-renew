import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Button } from '../../components/ui/Button'
import { Icon } from '../../components/ui/Icon'
import { Note } from '../../components/ui/Misc'
import { controlClass } from '../../components/ui/TextField'
import { ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

/** Covers the screen after the idle time from Settings (TR-FE-13). The page underneath stays
 * as it was, so typed work is not lost; the password unlocks it. */
export function LockScreen({ onUnlock }: { onUnlock: () => void }) {
  const { user, signIn, signOut } = useAuth()
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const id = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = dialog.current
    // A modal dialog keeps keyboard focus inside and blocks the page behind it.
    if (d && !d.open && typeof d.showModal === 'function') d.showModal()
  }, [])
  if (!user) return null

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await signIn(user.username, password)
      setPassword('')
      onUnlock()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not unlock. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby={`${id}-title`}
      onCancel={(e) => e.preventDefault()}
      className="m-0 grid h-full max-h-none w-full max-w-none place-items-center bg-bg p-4 backdrop:bg-bg"
    >
      <form onSubmit={submit} className="w-full max-w-[380px] rounded-card border border-line bg-card p-6 shadow-card">
        <div className="mb-3 flex items-center gap-2.5 text-accent-dark">
          <Icon name="lock" className="h-6 w-6" />
          <h1 id={`${id}-title`} className="text-[20px]">
            Screen locked
          </h1>
        </div>
        <p className="mt-0 mb-4 text-muted">
          Locked after a period without use. Enter the password for <b className="text-text">{user.username}</b> to
          continue.
        </p>
        <div className="flex flex-col gap-3">
          {error ? <Note tone="error">{error}</Note> : null}
          <label htmlFor={id} className="text-[13px] font-medium text-label">
            Password
          </label>
          <input
            id={id}
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className={controlClass}
          />
          <Button type="submit" variant="primary" busy={busy} disabled={!password}>
            Unlock
          </Button>
          <Button variant="ghost" onClick={() => void signOut()}>
            Sign out instead
          </Button>
        </div>
      </form>
    </dialog>
  )
}
