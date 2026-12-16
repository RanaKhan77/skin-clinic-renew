import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint, Note } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { settingKeys, useLicence, type Licence } from './settingsApi'

// F-02 licence details (REQ-ACC-009) on Organisation and print (F-03-T04; PRD req. 11). Over the
// licence only warns; nothing is ever blocked. Saved with the version loaded (inv#11).

type Field = 'licence_holder' | 'licence_users_allowed' | 'licence_branches_allowed' | 'support_ends_on'

export function LicenceForm() {
  const licence = useLicence()
  return (
    <Card>
      <CardHead title="Licence" />
      <CardBody>
        <form aria-label="Licence" noValidate className="flex flex-col gap-4" onSubmit={(e) => e.preventDefault()}>
          {licence.isPending ? (
            <LoadingState label="Loading the licence…" />
          ) : licence.isError ? (
            <ErrorState message={licence.error.message} onRetry={() => void licence.refetch()} />
          ) : (
            <LicenceFields key={licence.data.version} data={licence.data} />
          )}
        </form>
      </CardBody>
    </Card>
  )
}

const count = (text: string): number | null | 'bad' => {
  const t = text.trim()
  if (t === '') return null
  return /^\d+$/.test(t) ? Number(t) : 'bad'
}

function LicenceFields({ data }: { data: Licence }) {
  const client = useQueryClient()
  const [holder, setHolder] = useState(data.licence_holder ?? '')
  const [users, setUsers] = useState(data.licence_users_allowed?.toString() ?? '')
  const [branches, setBranches] = useState(data.licence_branches_allowed?.toString() ?? '')
  const [ends, setEnds] = useState(data.support_ends_on ?? '')
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  const save = useMutation({
    mutationFn: (body: Omit<Licence, 'version'>) =>
      api<Licence>('/admin/organisation/licence', { method: 'PUT', json: { ...body, version: data.version } }),
    onSuccess: (next) => {
      setSaved(true)
      client.setQueryData(settingKeys.licence, next)
      void client.invalidateQueries({ queryKey: ['admin', 'licence-status'] })
    },
    onError: (err) => {
      if (err instanceof ApiError && err.field && ['licence_holder', 'licence_users_allowed', 'licence_branches_allowed', 'support_ends_on'].includes(err.field))
        setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    setSaved(false)
    const u = count(users)
    const b = count(branches)
    const found: Partial<Record<Field, string>> = {}
    if (u === 'bad') found.licence_users_allowed = 'Enter a whole number, or leave it empty for no limit'
    if (b === 'bad') found.licence_branches_allowed = 'Enter a whole number, or leave it empty for no limit'
    setErrors(found)
    if (u === 'bad' || b === 'bad') return
    save.mutate({
      licence_holder: holder.trim() || null,
      licence_users_allowed: u,
      licence_branches_allowed: b,
      support_ends_on: ends || null,
    })
  }

  return (
    <>
      {error ? <Note tone="error">{error}</Note> : null}
      {saved ? <Note tone="ok">Licence saved.</Note> : null}
      <div className="grid gap-4 md:grid-cols-2">
        <TextField label="Licence holder" className="md:col-span-2" maxLength={150} value={holder} onChange={(e) => setHolder(e.target.value)} error={errors.licence_holder} />
        <TextField label="Users allowed" type="number" min={0} inputMode="numeric" value={users} onChange={(e) => setUsers(e.target.value)} error={errors.licence_users_allowed} />
        <TextField label="Branches allowed" type="number" min={0} inputMode="numeric" value={branches} onChange={(e) => setBranches(e.target.value)} error={errors.licence_branches_allowed} />
        <TextField label="Support ends on" type="date" value={ends} onChange={(e) => setEnds(e.target.value)} error={errors.support_ends_on} />
      </div>
      <Hint>Over the licence the administrator is warned; nothing is blocked. Empty means no limit.</Hint>
      <div className="flex justify-end">
        <Button variant="primary" busy={save.isPending} onClick={submit}>
          Save licence
        </Button>
      </div>
    </>
  )
}
