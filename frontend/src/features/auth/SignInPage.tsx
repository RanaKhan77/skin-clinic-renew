import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Navigate, useLocation } from 'react-router'
import { z } from 'zod'
import { Button } from '../../components/ui/Button'
import { BrandMark, Note } from '../../components/ui/Misc'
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
        <div className="mb-5 flex items-center justify-center gap-2.5">
          <BrandMark />
          <span>
            <b className="block text-[15px]">Renew Aesthetics</b>
            <span className="text-[12px] text-muted">Patient and treatment platform</span>
          </span>
        </div>
        <section className="rounded-card border border-line bg-card p-6 shadow-card" aria-labelledby="signin-title">
          <h1 id="signin-title" className="mb-1 text-[20px]">
            Sign in
          </h1>
          <p className="mt-0 mb-5 text-muted">Use your clinic username or mobile number.</p>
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
        </section>
        <p className="mt-4 text-center text-[12.5px] text-faint">Forgot your password? Ask the clinic administrator.</p>
      </div>
    </main>
  )
}
