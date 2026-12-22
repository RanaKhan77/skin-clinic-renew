import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useState, type ReactNode } from 'react'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { PanelCancel, SidePanel } from '../../components/ui/SidePanel'
import { Hint, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { TextArea, TextField } from '../../components/ui/TextField'
import { api, ApiError, newRequestId } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { useDepartmentsOf } from '../admin/adminApi'
import { plainNumber, useCatalogue, useOptions, type FieldMeta, type MasterMeta, type MasterRecord, type MasterRow, type RefOut, type Values } from './mastersApi'

// The generic master form (F-04-T5; PRD #25 req. 10; tech spec #25 §Screens): every field is drawn
// from the catalogue's field list, so the screen and the server read one declaration. The server
// validates every value again (inv#3); the screen checks only what is required.

/** Booleans the server turns on when a new record does not say (no default is in the catalogue). */
const BOOL_DEFAULT_TRUE = new Set(['is_clinical'])
/** Booleans where empty means "use the setting" (procedure master: pay before the queue). */
const NULLABLE_BOOLS = new Set(['payment_before_queue'])
const NUMERIC = new Set(['int', 'money', 'rate', 'quantity'])

type Draft = Record<string, unknown>
type Errors = Record<string, string>

/** A stored value as the control shows it. */
function toDraft(field: FieldMeta, value: unknown, creating: boolean): unknown {
  if (field.type === 'bool') {
    if (value === null || value === undefined) {
      if (NULLABLE_BOOLS.has(field.name)) return null
      return creating ? BOOL_DEFAULT_TRUE.has(field.name) : false
    }
    return Boolean(value)
  }
  if (field.type === 'file') return value ?? null
  if (value === null || value === undefined) {
    if (creating && field.type === 'choice' && field.required) return field.choices[0] ?? ''
    return ''
  }
  if (field.type === 'time') return String(value).slice(0, 5)
  if (field.type === 'rate' || field.type === 'quantity') return plainNumber(value)
  return String(value)
}

/** The control's value as the API takes it (null for an empty value). */
function toValue(field: FieldMeta, draft: unknown): unknown {
  if (field.type === 'bool') return draft === null ? null : Boolean(draft)
  if (field.type === 'file') return draft ?? null
  const text = String(draft ?? '').trim()
  if (text === '') return null
  if (field.type === 'int') return /^-?\d+$/.test(text) ? Number(text) : text
  if (field.type === 'ref') return /^\d+$/.test(text) ? Number(text) : text
  return text
}

function isEmpty(field: FieldMeta, draft: unknown): boolean {
  if (field.type === 'bool') return false
  if (field.type === 'file') return draft === null || draft === undefined
  return String(draft ?? '').trim() === ''
}

/** The field changes were saved but the status change after them failed (Verify R7). */
class PartlySaved extends Error {
  readonly reason: unknown
  readonly row: MasterRow
  constructor(reason: unknown, row: MasterRow) {
    super('partly saved')
    this.reason = reason
    this.row = row
  }
}

export type RenderField = (field: FieldMeta, value: unknown, set: (value: unknown) => void, error: string | undefined) => ReactNode | undefined

/**
 * The fields of one master record as a form. Creating posts with a request id (inv#11); editing
 * sends only the changed values with the version the form holds; unticking Active deactivates it
 * afterwards. ``onSaved`` gets the saved row and whether it was created. When the changes were
 * saved but the status change after them failed, the form reloads the record, says so, and keeps
 * the server's values and status (there is no single call for both in the API).
 */
export function MasterFields({
  meta,
  record,
  version,
  formId,
  onSaved,
  onBusy,
  renderField,
  fileCategories = {},
  activeToggle = true,
  className = 'grid gap-4 md:grid-cols-2',
}: {
  meta: MasterMeta
  record: MasterRecord | MasterRow | null
  /** The version to send, when a caller tracks it (child rows move the record's version). */
  version?: number
  formId: string
  onSaved: (row: MasterRow, created: boolean) => void
  onBusy?: (busy: boolean) => void
  renderField?: RenderField
  /** Stored-file category per file field (for example doctor_photo). */
  fileCategories?: Record<string, string>
  /** Whether an existing record shows the Active box (simple lists change status on the list). */
  activeToggle?: boolean
  className?: string
}) {
  const client = useQueryClient()
  const creating = record === null
  const [requestId] = useState(newRequestId)
  const draftOf = (values: Values | undefined): Draft => Object.fromEntries(meta.fields.map((f) => [f.name, toDraft(f, values?.[f.name], creating)]))
  const [initial, setInitial] = useState<Draft>(() => draftOf(record?.values))
  const [draft, setDraft] = useState<Draft>(initial)
  const [active, setActive] = useState(record?.is_active ?? true)
  // What the server holds after a partly saved edit: its version and status.
  const [saved, setSaved] = useState<{ version: number; isActive: boolean } | null>(null)
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState<string | null>(null)
  const [refs, setRefs] = useState<Record<string, RefOut>>(record && 'refs' in record ? record.refs : {})
  const serverActive = saved?.isActive ?? record?.is_active ?? true

  const save = useMutation({
    mutationFn: async () => {
      if (record === null) {
        const body: Values = {}
        for (const f of meta.fields) {
          const value = toValue(f, draft[f.name])
          if (value !== null) body[f.name] = value
        }
        return { row: await api<MasterRow>(`/admin/masters/${meta.key}`, { json: body, idempotencyKey: requestId }), created: true }
      }
      const changes: Values = {}
      for (const f of meta.fields) {
        const now = toValue(f, draft[f.name])
        if (JSON.stringify(now) !== JSON.stringify(toValue(f, initial[f.name]))) changes[f.name] = now
      }
      const held = version ?? record.version
      let row: MasterRow = { ...record, version: saved ? Math.max(saved.version, held) : held }
      const changed = Object.keys(changes).length > 0
      if (changed) {
        row = await api<MasterRow>(`/admin/masters/${meta.key}/${record.id}`, { method: 'PATCH', json: { ...changes, version: row.version } })
      }
      if (activeToggle && !record.locked && active !== serverActive) {
        try {
          row = await api<MasterRow>(`/admin/masters/${meta.key}/${record.id}/${active ? 'reactivate' : 'deactivate'}`, {
            json: { version: row.version },
          })
        } catch (err) {
          throw changed ? new PartlySaved(err, row) : err
        }
      }
      return { row, created: false }
    },
    onSuccess: async ({ row, created }) => {
      await client.invalidateQueries({ queryKey: ['masters'] })
      onSaved(row, created)
    },
    onError: async (err) => {
      if (err instanceof PartlySaved && record !== null) {
        const reason = err.reason instanceof ApiError ? err.reason.message : String(err.reason)
        let fresh: MasterRow | MasterRecord = err.row
        try {
          fresh = await api<MasterRecord>(`/admin/masters/${meta.key}/${record.id}`)
        } catch {
          // The saved row from the edit is the best copy the form has.
        }
        const next = draftOf(fresh.values)
        setInitial(next)
        setDraft(next)
        setSaved({ version: fresh.version, isActive: fresh.is_active })
        setActive(fresh.is_active)
        if ('refs' in fresh) setRefs(fresh.refs)
        await client.invalidateQueries({ queryKey: ['masters'] })
        setError(`Your changes were saved, but the record could not be ${active ? 'reactivated' : 'deactivated'}: ${reason}`)
        return
      }
      if (err instanceof ApiError && err.field && meta.fields.some((f) => f.name === err.field)) setErrors({ [err.field]: err.message })
      else setError(err instanceof ApiError ? err.message : String(err))
    },
  })

  useEffect(() => onBusy?.(save.isPending), [onBusy, save.isPending])

  const submit = () => {
    setError(null)
    const found: Errors = {}
    for (const f of meta.fields) if (f.required && isEmpty(f, draft[f.name])) found[f.name] = 'This is required'
    setErrors(found)
    if (Object.keys(found).length === 0) save.mutate()
  }

  const set = (name: string) => (value: unknown) => setDraft((d) => ({ ...d, [name]: value }))

  return (
    <form
      id={formId}
      noValidate
      aria-label={meta.title}
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      {error ? <Note tone="error">{error}</Note> : null}
      {record?.locked ? <Note tone="info">The system needs this value: its name and code cannot change and it cannot be deactivated.</Note> : null}
      <div className={className}>
        {meta.fields.map((f) => {
          const custom = renderField?.(f, draft[f.name], set(f.name), errors[f.name])
          if (custom !== undefined) return <div key={f.name}>{custom}</div>
          return (
            <FieldControl
              key={f.name}
              field={f}
              value={draft[f.name]}
              onChange={set(f.name)}
              error={errors[f.name]}
              current={refs[f.name]}
              disabled={(!creating && f.immutable) || (!!record?.locked && (f.name === 'name' || f.name === 'code'))}
              fileCategory={fileCategories[f.name]}
            />
          )
        })}
      </div>
      {record !== null && activeToggle && !record.locked ? (
        <Checkbox label="Active (untick to deactivate; records that use it keep it)" checked={active} onChange={(e) => setActive(e.target.checked)} />
      ) : null}
    </form>
  )
}

/** One field's control, chosen by its type. */
function FieldControl({
  field,
  value,
  onChange,
  error,
  current,
  disabled,
  fileCategory,
}: {
  field: FieldMeta
  value: unknown
  onChange: (value: unknown) => void
  error?: string
  current?: RefOut
  disabled?: boolean
  fileCategory?: string
}) {
  const common = { label: field.label, required: field.required, error, disabled }
  const hint = rangeHint(field)
  switch (field.type) {
    case 'long_text':
      return <TextArea {...common} className="col-span-full" value={String(value ?? '')} onChange={(e) => onChange(e.target.value)} />
    case 'bool':
      return (
        <div className="flex items-end pb-2">
          <Checkbox label={field.label} checked={value === true} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
        </div>
      )
    case 'date':
    case 'time':
      return <TextField {...common} type={field.type} value={String(value ?? '')} onChange={(e) => onChange(e.target.value)} />
    case 'choice':
      return (
        <Select
          {...common}
          value={String(value ?? '')}
          onChange={(e) => onChange(e.target.value)}
          options={[...(field.required ? [] : [{ value: '', label: '—' }]), ...field.choices.map((c) => ({ value: c, label: choiceLabel(c) }))]}
        />
      )
    case 'ref':
      return <RefSelect field={field} value={String(value ?? '')} onChange={onChange} error={error} current={current} disabled={disabled} />
    case 'file':
      return <FileField field={field} value={value as number | null} onChange={onChange} error={error} category={fileCategory} />
    default:
      return (
        <TextField
          {...common}
          hint={hint}
          inputMode={field.type === 'int' ? 'numeric' : NUMERIC.has(field.type) ? 'decimal' : undefined}
          maxLength={field.max_length ?? undefined}
          value={String(value ?? '')}
          onChange={(e) => onChange(e.target.value)}
        />
      )
  }
}

function rangeHint(field: FieldMeta): string | undefined {
  if (!NUMERIC.has(field.type)) return undefined
  const { minimum: min, maximum: max } = field
  if (min !== null && max !== null) return `${plain(min)} to ${plain(max)}`
  if (min !== null && Number(min) > 0) return `At least ${plain(min)}`
  return undefined
}
const plain = (v: string | number) => String(v).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
const choiceLabel = (c: string) => (c.length <= 2 ? c : c.charAt(0).toUpperCase() + c.slice(1).replace(/_/g, ' '))

/** A choice from another master: its active values, plus the value the record holds even when it
 *  is now inactive (a deactivated value stays on the records that use it, PRD #25 req. 1). */
function RefSelect({
  field,
  value,
  onChange,
  error,
  current,
  disabled,
}: {
  field: FieldMeta
  value: string
  onChange: (value: unknown) => void
  error?: string
  current?: RefOut
  disabled?: boolean
}) {
  const catalogue = useCatalogue()
  const isMaster = (catalogue.data ?? []).some((m) => m.key === field.ref)
  const options = useOptions(field.ref, isMaster)
  const departments = useDepartmentOptions(field.ref === 'departments')
  const target = (catalogue.data ?? []).find((m) => m.key === field.ref)
  let list: { value: string | number; label: string }[] = []
  if (isMaster && target) {
    const nameField = target.fields.find((f) => f.name === 'name') ?? target.fields.find((f) => f.name === 'label') ?? target.fields[0]
    list = (options.data?.items ?? []).map((r) => ({ value: r.id, label: String(r.values[nameField?.name ?? 'name'] ?? r.id) }))
  } else if (field.ref === 'departments') {
    list = departments.options
  }
  if (value && !list.some((o) => String(o.value) === value)) {
    list = [{ value, label: current ? (current.is_active ? current.name : `${current.name} (inactive)`) : '(inactive value)' }, ...list]
  }
  const unavailable = !isMaster && field.ref === 'departments' && !departments.available
  return (
    <Select
      label={field.label}
      required={field.required}
      error={error}
      disabled={disabled}
      hint={unavailable ? 'Departments are listed for users who may view Branches & locations.' : options.isError ? 'The choices could not be loaded.' : undefined}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      options={[{ value: '', label: field.required ? 'Choose…' : '—' }, ...list]}
    />
  )
}

/** F-02's active departments of the user's branches, when the user may list them. */
function useDepartmentOptions(enabled: boolean) {
  const { can, user } = useAuth()
  const available = can('admin.branches.view')
  const branches = user?.branches ?? []
  const results = useDepartmentsOf(
    branches.map((b) => b.id),
    enabled && available,
  )
  const options = results.flatMap((r, i) =>
    (r.data ?? []).filter((d) => d.is_active).map((d) => ({ value: d.id, label: `${d.name} (${branches[i]?.code ?? ''})` })),
  )
  return { available, options }
}

/** A private file (photo, signature): uploaded through /files with its category; the record keeps
 *  the stored file's id (inv#12). */
function FileField({
  field,
  value,
  onChange,
  error,
  category,
}: {
  field: FieldMeta
  value: number | null
  onChange: (value: unknown) => void
  error?: string
  category?: string
}) {
  const { can } = useAuth()
  const [uploadError, setUploadError] = useState<string | undefined>()
  const [uploaded, setUploaded] = useState(false)
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      form.append('category', category ?? '')
      return api<{ id: number }>('/files', { form })
    },
    onSuccess: (file) => {
      onChange(file.id)
      setUploaded(true)
      setUploadError(undefined)
    },
    onError: (err) => setUploadError(err instanceof ApiError ? err.message : String(err)),
  })
  const allowed = !!category && can('files.upload')
  return (
    <div className="flex flex-col gap-2">
      <TextField
        label={field.label}
        type="file"
        accept="image/png,image/jpeg"
        disabled={!allowed || upload.isPending}
        error={uploadError ?? error}
        hint={allowed ? 'PNG or JPEG; kept private.' : 'Uploading needs the file upload permission.'}
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) upload.mutate(file)
        }}
      />
      <div className="flex flex-wrap items-center gap-2">
        <Hint>{uploaded ? 'Uploaded; save to keep it.' : value ? 'A file is set.' : 'No file.'}</Hint>
        {value && allowed ? (
          <Button size="sm" variant="ghost" onClick={() => { onChange(null); setUploaded(false) }}>
            Remove {field.label.toLowerCase()}
          </Button>
        ) : null}
      </div>
    </div>
  )
}

/** The add or edit dialog of a master record with the generic form. */
export function MasterFormDialog({
  meta,
  record,
  title,
  onClose,
  activeToggle,
}: {
  meta: MasterMeta
  record: MasterRecord | MasterRow | null
  title: string
  onClose: () => void
  activeToggle?: boolean
}) {
  const formId = useId()
  const [busy, setBusy] = useState(false)
  return (
    <SidePanel
      wide={meta.kind === 'rich'}
      title={title}
      onClose={onClose}
      footer={
        <>
          <PanelCancel>{meta.may_manage ? 'Cancel' : 'Close'}</PanelCancel>
          {meta.may_manage ? (
            <Button type="submit" form={formId} variant="primary" busy={busy}>
              Save
            </Button>
          ) : null}
        </>
      }
    >
      <MasterFields
        meta={meta}
        record={record}
        formId={formId}
        onSaved={onClose}
        onBusy={setBusy}
        activeToggle={activeToggle}
        className={meta.kind === 'rich' ? 'grid gap-4 md:grid-cols-2 xl:grid-cols-3' : 'grid gap-4'}
      />
    </SidePanel>
  )
}
