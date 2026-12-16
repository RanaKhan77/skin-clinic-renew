import { useId, useState, type FormEvent } from 'react'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ScreenCover } from '../../components/ui/Dialog'
import { Emphasis, FormTitle, Lead, Note } from '../../components/ui/Misc'
import { controlClass, FieldLabel } from '../../components/ui/TextField'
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
    // A modal cover keeps keyboard focus inside and blocks the page behind it.
    <ScreenCover labelledBy={`${id}-title`}>
      <Card className="w-full max-w-[380px] p-6">
        <form onSubmit={submit}>
          <FormTitle id={`${id}-title`} icon="lock" className="mb-3">
            Screen locked
          </FormTitle>
          <Lead className="mt-0 mb-4">
            Locked after a period without use. Enter the password for <Emphasis>{user.username}</Emphasis> to
            continue.
          </Lead>
          <div className="flex flex-col gap-3">
            {error ? <Note tone="error">{error}</Note> : null}
            <FieldLabel htmlFor={id}>Password</FieldLabel>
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
      </Card>
    </ScreenCover>
  )
}
