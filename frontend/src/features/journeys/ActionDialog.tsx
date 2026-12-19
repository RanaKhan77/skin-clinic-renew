import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { Note } from '../../components/ui/Misc'
import { TextArea } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useRequestId } from '../reception/idempotency'
import { keys } from './journeysApi'

/** The one text a dialog asks for (outcome notes, a reason, a note); empty is refused on the screen with ``empty``. */
export type DialogText = { label: string; field: string; empty: string; max: number; hint?: string }

/**
 * A dialog that sends one journey action: a confirmation (hold, resume, mark completed) or one with a
 * required text (complete, discontinue, reopen, undo, add a note). The request id is the same for
 * the same content, so a second click answers once (inv#11). A refusal of the server names its field;
 * anything else shows above the form.
 */
export function ActionDialog({
  title,
  confirm,
  tone = 'primary',
  path,
  method = 'POST',
  build,
  text,
  children,
  wide,
  onClose,
  onDone,
}: {
  title: string
  confirm: string
  tone?: 'primary' | 'danger'
  path: string
  method?: 'POST' | 'PATCH'
  build: (text: string) => Record<string, unknown>
  text?: DialogText
  children?: ReactNode
  wide?: boolean
  onClose: () => void
  onDone: (out: unknown) => void
}) {
  const queryClient = useQueryClient()
  const request = useRequestId()
  const [value, setValue] = useState('')
  const [fieldError, setFieldError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const send = useMutation({
    mutationFn: () => {
      const body = build(value.trim())
      return api<unknown>(path, { method, json: body, idempotencyKey: request.idFor(body) })
    },
    onSuccess: (out) => {
      request.forget()
      void queryClient.invalidateQueries({ queryKey: keys.all })
      void queryClient.invalidateQueries({ queryKey: ['appointments'] })
      onDone(out)
    },
    onError: (err) => {
      if (!(err instanceof ApiError)) return setError(String(err))
      if (text && err.field === text.field) return setFieldError(err.message)
      // An outdated copy: load the journey again, so a retry sends the new version.
      if (err.code === 'stale_record') void queryClient.invalidateQueries({ queryKey: keys.all })
      setError(err.message)
    },
  })
  const submit = () => {
    setError(null)
    if (text && !value.trim()) return setFieldError(text.empty)
    setFieldError(undefined)
    send.mutate()
  }
  return (
    <Dialog
      title={title}
      wide={wide}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant={tone === 'danger' ? 'danger' : 'primary'} busy={send.isPending} onClick={submit}>
            {confirm}
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {error ? <Note tone="error">{error}</Note> : null}
        {children}
        {text ? (
          <TextArea
            label={text.label}
            required
            maxLength={text.max}
            hint={text.hint}
            error={fieldError}
            value={value}
            onChange={(e) => {
              setValue(e.target.value)
              setFieldError(undefined)
            }}
          />
        ) : null}
      </form>
    </Dialog>
  )
}
