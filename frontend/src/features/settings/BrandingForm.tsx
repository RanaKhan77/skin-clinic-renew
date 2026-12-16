import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextArea, TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { brandingPath, settingKeys, useBranding, type Branding } from './settingsApi'

// F-02 branding (REQ-ACC-008) on Organisation and print (F-03-T04; PRD req. 10, 11): the
// organisation's, or a branch's own (an empty field there uses the organisation's value). The logo is
// uploaded as a "logo" file and kept by its id. Saved with the version loaded (inv#11).

type Field = 'display_name' | 'accent_colour' | 'bill_header_lines' | 'logo_file_id'

export function BrandingForm() {
  const { user } = useAuth()
  const [branchId, setBranchId] = useState<number | null>(null)
  const branding = useBranding(branchId)

  return (
    <Card>
      <CardHead title="Branding" />
      <CardBody>
        <form aria-label="Branding" noValidate className="flex flex-col gap-4" onSubmit={(e) => e.preventDefault()}>
          <Select
            label="Branding for"
            value={branchId ?? ''}
            onChange={(e) => setBranchId(e.target.value === '' ? null : Number(e.target.value))}
            options={[
              { value: '', label: 'Whole organisation' },
              ...(user?.branches ?? []).map((b) => ({ value: b.id, label: `${b.code} · ${b.name}` })),
            ]}
          />
          {branding.isPending ? (
            <LoadingState label="Loading the branding…" />
          ) : branding.isError ? (
            <ErrorState message={branding.error.message} onRetry={() => void branding.refetch()} />
          ) : (
            <BrandingFields key={`${branchId ?? 'org'}:${branding.data.version}`} branchId={branchId} data={branding.data} />
          )}
        </form>
      </CardBody>
    </Card>
  )
}

function BrandingFields({ branchId, data }: { branchId: number | null; data: Branding }) {
  const client = useQueryClient()
  const { reloadUser } = useAuth()
  const [name, setName] = useState(data.display_name ?? '')
  const [accent, setAccent] = useState(data.accent_colour ?? '')
  const [lines, setLines] = useState(data.bill_header_lines ?? '')
  const [logo, setLogo] = useState<number | null>(data.logo_file_id)
  const [uploaded, setUploaded] = useState(false)
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      form.append('category', 'logo')
      return api<{ id: number }>('/files', { form })
    },
    onSuccess: (file) => {
      setLogo(file.id)
      setUploaded(true)
      setErrors((e) => ({ ...e, logo_file_id: undefined }))
    },
    onError: (err) => setErrors((e) => ({ ...e, logo_file_id: err instanceof ApiError ? err.message : String(err) })),
  })
  const save = useMutation({
    mutationFn: (body: Omit<Branding, 'version'>) =>
      api<Branding>(brandingPath(branchId), { method: 'PUT', json: { ...body, version: data.version } }),
    onSuccess: (next) => {
      setSaved(true)
      client.setQueryData(settingKeys.branding(branchId), next)
      void client.invalidateQueries({ queryKey: ['admin', 'print-header'] })
      void reloadUser() // the shell shows the new name and colour
    },
    onError: (err) => {
      if (err instanceof ApiError && err.field && ['display_name', 'accent_colour', 'bill_header_lines', 'logo_file_id'].includes(err.field))
        setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  const submit = () => {
    setError(null)
    setSaved(false)
    const colour = accent.trim()
    if (colour && !/^#[0-9A-Fa-f]{6}$/.test(colour)) {
      setErrors({ accent_colour: 'Enter a colour as # and six hex digits, for example #0f766e' })
      return
    }
    setErrors({})
    save.mutate({
      display_name: name.trim() || null,
      logo_file_id: logo,
      accent_colour: colour || null,
      bill_header_lines: lines.trim() || null,
    })
  }

  const inherit = branchId !== null ? 'Empty uses the organisation’s value.' : undefined
  return (
    <>
      {error ? <Note tone="error">{error}</Note> : null}
      {saved ? <Note tone="ok">Branding saved.</Note> : null}
      <div className="grid gap-4 md:grid-cols-2">
        <TextField label="Display name" maxLength={150} value={name} onChange={(e) => setName(e.target.value)} hint={inherit} error={errors.display_name} />
        <TextField
          label="Accent colour"
          placeholder="#0f766e"
          maxLength={7}
          value={accent}
          onChange={(e) => setAccent(e.target.value)}
          hint={inherit ?? 'Empty uses the standard teal.'}
          error={errors.accent_colour}
        />
        <TextArea
          label="Header lines"
          className="md:col-span-2"
          value={lines}
          onChange={(e) => setLines(e.target.value)}
          hint="One line each, printed under the name on bills."
          error={errors.bill_header_lines}
        />
        <div className="flex flex-col gap-2 md:col-span-2">
          <TextField
            label="Logo"
            type="file"
            accept="image/png,image/jpeg"
            hint="PNG or JPEG."
            error={errors.logo_file_id}
            disabled={upload.isPending}
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) upload.mutate(file)
            }}
          />
          <div className="flex flex-wrap items-center gap-2">
            <Hint>{uploaded ? 'Logo uploaded; save to use it.' : logo ? 'A logo is set.' : 'No logo.'}</Hint>
            {logo ? (
              <Button size="sm" variant="ghost" onClick={() => { setLogo(null); setUploaded(false) }}>
                Remove logo
              </Button>
            ) : null}
          </div>
        </div>
      </div>
      <div className="flex justify-end">
        <Button variant="primary" busy={save.isPending} onClick={submit}>
          Save branding
        </Button>
      </div>
    </>
  )
}
