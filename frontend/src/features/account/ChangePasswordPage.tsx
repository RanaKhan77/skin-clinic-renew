import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useNavigate } from 'react-router'
import { z } from 'zod'
import { Button } from '../../components/ui/Button'
import { Card, CardBody } from '../../components/ui/Card'
import { Note, PageHeader } from '../../components/ui/Misc'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

// F-02-T05 (PRD req. 6; REQ-ACC-006, REQ-ACC-010). Not in the prototype: drawn in its style.
// The same screen serves the forced change after an administrator's reset (the app sends the user
// here and nowhere else) and a user's own change from the shell. The strength rule lives on the
// server; its message is shown under the field it names.
const schema = z
  .object({
    current: z.string().min(1, 'Enter your current password'),
    new: z.string().min(1, 'Enter a new password'),
    confirm: z.string().min(1, 'Enter the new password again'),
  })
  .refine((v) => v.new === v.confirm, { path: ['confirm'], message: 'The two new passwords do not match' })
type Values = z.infer<typeof schema>

export function ChangePasswordPage() {
  const { user, reloadUser } = useAuth()
  const navigate = useNavigate()
  const forced = user?.must_change_password ?? false
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const {
    register,
    handleSubmit,
    reset,
    setError: setFieldError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { current: '', new: '', confirm: '' } })

  const onSubmit = handleSubmit(async (values) => {
    setError(null)
    setDone(false)
    try {
      await api('/auth/change-password', { json: { current: values.current, new: values.new } })
    } catch (err) {
      if (err instanceof ApiError && (err.field === 'current' || err.field === 'new')) {
        setFieldError(err.field, { message: err.message })
      } else {
        setError(err instanceof ApiError ? err.message : 'The password could not be changed. Please try again.')
      }
      return
    }
    reset()
    await reloadUser()
    if (forced) navigate('/', { replace: true })
    else setDone(true)
  })

  return (
    <>
      <PageHeader
        title="Change your password"
        description={
          forced
            ? 'An administrator set a temporary password. Choose your own to continue.'
            : 'Your other sessions are signed out when the password changes.'
        }
      />
      <Card className="w-full max-w-xl">
        <CardBody>
          <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
            {error ? <Note tone="error">{error}</Note> : null}
            {done ? <Note tone="ok">Your password has been changed.</Note> : null}
            <TextField
              label="Current password"
              type="password"
              autoComplete="current-password"
              required
              hint={forced ? 'The temporary password you were given.' : undefined}
              error={errors.current?.message}
              {...register('current')}
            />
            <TextField
              label="New password"
              type="password"
              autoComplete="new-password"
              required
              hint="Mix letters with numbers or symbols; the clinic sets the minimum length."
              error={errors.new?.message}
              {...register('new')}
            />
            <TextField
              label="Confirm new password"
              type="password"
              autoComplete="new-password"
              required
              error={errors.confirm?.message}
              {...register('confirm')}
            />
            <div className="flex justify-end">
              <Button type="submit" variant="primary" busy={isSubmitting}>
                Change password
              </Button>
            </div>
          </form>
        </CardBody>
      </Card>
    </>
  )
}
