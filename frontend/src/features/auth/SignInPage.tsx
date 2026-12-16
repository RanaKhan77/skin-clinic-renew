import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Navigate, useLocation } from 'react-router'
import { z } from 'zod'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { BrandLockup, Footnote, FormTitle, Lead, Note } from '../../components/ui/Misc'
import { TextField } from '../../components/ui/TextField'
import { ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'

// Not in the prototype: drawn in its style (brand mark, white card on the grey ground, teal button).
const schema = z.object({
  login: z.string().trim().min(1, 'Enter your username or mobile number'),
  password: z.string().min(1, 'Enter your password'),
})
type Values = z.infer<typeof schema>

export function SignInPage() {
  const { status, signIn } = useAuth()
  const location = useLocation()
  const [error, setError] = useState<string | null>(null)
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { login: '', password: '' } })

  const from = (location.state as { from?: string } | null)?.from ?? '/'
  if (status === 'signedIn') return <Navigate to={from} replace />

  const onSubmit = handleSubmit(async (values) => {
    setError(null)
    try {
      await signIn(values.login, values.password)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sign-in failed. Please try again.')
    }
  })

  return (
    <main className="grid min-h-screen place-items-center p-4">
      <div className="w-full max-w-[400px]">
        <BrandLockup name="Renew Aesthetics" tagline="Patient and treatment platform" className="mb-5" />
        <Card className="p-6" aria-labelledby="signin-title">
          <FormTitle id="signin-title" className="mb-1">
            Sign in
          </FormTitle>
          <Lead className="mt-0 mb-5">Use your clinic username or mobile number.</Lead>
          <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
            {error ? <Note tone="error">{error}</Note> : null}
            <TextField
              label="Username or mobile"
              autoComplete="username"
              autoFocus
              required
              error={errors.login?.message}
              {...register('login')}
            />
            <TextField
              label="Password"
              type="password"
              autoComplete="current-password"
              required
              error={errors.password?.message}
              {...register('password')}
            />
            <Button type="submit" variant="primary" size="big" busy={isSubmitting} className="mt-1 w-full">
              Sign in
            </Button>
          </form>
        </Card>
        <Footnote className="mt-4">Forgot your password? Ask the clinic administrator.</Footnote>
      </div>
    </main>
  )
}
