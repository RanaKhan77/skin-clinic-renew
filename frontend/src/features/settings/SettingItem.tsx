import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type ReactNode } from 'react'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { ChoiceGroup } from '../../components/ui/ChoiceGroup'
import { Badge, Note } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { SettingRow, SettingText } from '../../components/ui/SettingRow'
import { Switch } from '../../components/ui/Switch'
import { TextArea, TextField } from '../../components/ui/TextField'
import { api, ApiError } from '../../lib/api'
import { formatValue, formatWhen, humanise, targetFor, type SettingEntry, type Target } from './settingsApi'

// One setting on Admin › Settings (F-03-T04; PRD req. 11; prototype switch-row). A change is saved
// at once (switch, choice, list) or when the field is left or Enter is pressed (number, time, text),
// with the version the screen loaded (inv#11); the answer replaces the row, so the new value and
// last change show at once. The server checks the permission, range and stage of every change.

const SCOPE_NOUN = { organisation: '', branch: 'branch', role: 'role', user: 'user' }

/** A change refused because someone else saved first (409): the value that was not saved, or a
 * reset. Held by the area, so it survives the reload that remounts the row (Verify D1). */
export type Conflict = { attempted: unknown } | { reset: true }

function conflictMessage(entry: SettingEntry, conflict: Conflict): string {
  if ('attempted' in conflict && JSON.stringify(conflict.attempted) === JSON.stringify(entry.value)) {
    return 'Another change already saved this value.'
  }
  const lost = 'reset' in conflict ? 'Your reset was not saved' : `Your value ${formatValue(entry, conflict.attempted)} was not saved`
  return `Another change was saved: the value is now ${formatValue(entry, entry.value)}. ${lost}; enter it again if it is still needed.`
}

export function SettingItem({
  entry,
  target,
  queryKey,
  conflict,
  onConflict,
}: {
  entry: SettingEntry
  target: Target
  queryKey: readonly unknown[]
  conflict?: Conflict
  onConflict: (conflict: Conflict | undefined) => void
}) {
  const client = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const body = targetFor(entry.scope, target)
  // A role- or user-scoped value is set for one role or user: until one is chosen, only shown.
  const needsTarget = (entry.scope === 'role' || entry.scope === 'user') && Object.keys(body).length === 0
  const editable = entry.can_change && !needsTarget

  const replace = (next: SettingEntry) => {
    setError(null)
    onConflict(undefined)
    client.setQueryData<SettingEntry[]>(queryKey, (old) => old?.map((e) => (e.key === next.key ? next : e)))
  }
  const fail = (err: unknown, refused: Conflict) => {
    if (err instanceof ApiError && err.status === 409) {
      // Someone else changed the setting: reload the area, so the row shows their value and the
      // next save sends the current version (Verify R6); the notice is kept by the area (D1).
      setError(null)
      onConflict(refused)
      void client.invalidateQueries({ queryKey })
      return
    }
    setError(err instanceof ApiError ? err.message : String(err))
  }
  const save = useMutation({
    mutationFn: (value: unknown) =>
      api<SettingEntry>(`/admin/settings/${entry.key}`, { method: 'PUT', json: { value, version: entry.version, ...body } }),
    onSuccess: replace,
    onError: (err, value) => fail(err, { attempted: value }),
  })
  const reset = useMutation({
    mutationFn: () => api<SettingEntry>(`/admin/settings/${entry.key}/reset`, { json: { version: entry.version, ...body } }),
    onSuccess: replace,
    onError: (err) => fail(err, { reset: true }),
  })
  const shownError = error ?? (conflict ? conflictMessage(entry, conflict) : null)

  const badge = entry.installation_only ? (
    <Badge tone="blue">Set by the server installation</Badge>
  ) : entry.stage === 'later' ? (
    <Badge>Later stage</Badge>
  ) : null

  const meta = [
    `Default: ${formatValue(entry, entry.default)}`,
    entry.updated_at
      ? `Changed${entry.updated_by_name ? ` by ${entry.updated_by_name}` : ''} on ${formatWhen(entry.updated_at)}`
      : entry.source === 'organisation'
        ? 'Using the organisation-wide value'
        : 'Not changed',
    entry.stage === 'later' && entry.feature ? `Can be changed once ${entry.feature} is built` : null,
    needsTarget && entry.can_change ? `Choose a ${SCOPE_NOUN[entry.scope]} above to set its value` : null,
  ]
    .filter(Boolean)
    .join(' · ')

  const stacked = entry.type === 'text' || (entry.type === 'list' && !!entry.choices)
  const size = entry.type === 'bool' ? 'switch' : entry.type === 'int' || entry.type === 'decimal' || entry.type === 'time' ? 'sm' : 'md'

  let control: ReactNode
  if (entry.installation_only || entry.secret || (entry.stage === 'built' && !editable)) {
    // No control: the value as text (rows the user may not change, server-installation settings).
    control = <SettingText>{formatValue(entry, entry.value)}</SettingText>
  } else {
    control = (
      <Control
        entry={entry}
        disabled={!editable || save.isPending}
        error={shownError ?? undefined}
        onSave={(v, failed) => save.mutate(v, { onError: failed })}
      />
    )
  }

  return (
    <SettingRow label={entry.label} help={entry.help} badge={badge} meta={meta} stacked={stacked} size={stacked ? 'md' : size}>
      {control}
      {editable && entry.source === 'own' ? (
        <Button size="sm" variant="ghost" busy={reset.isPending} onClick={() => reset.mutate()}>
          {body.branch_id !== undefined ? 'Use the organisation-wide value' : 'Use the default'}
        </Button>
      ) : null}
      {shownError && (entry.type === 'bool' || entry.type === 'list' || entry.type === 'choice' || entry.type === 'master_ref') ? (
        <Note tone="error">{shownError}</Note>
      ) : null}
    </SettingRow>
  )
}

/** Saves a value; ``failed`` runs when the server refuses this save. */
type SaveValue = (value: unknown, failed?: () => void) => void

function Control({
  entry,
  disabled,
  error,
  onSave,
}: {
  entry: SettingEntry
  disabled: boolean
  error?: string
  onSave: SaveValue
}) {
  const { type, label } = entry
  if (type === 'bool') {
    return <Switch label={label} checked={entry.value === true} disabled={disabled} onChange={(e) => onSave(e.target.checked)} />
  }
  if (type === 'choice') {
    const options = (entry.choices ?? []).map((c) => ({ value: c, label: humanise(c) }))
    return (
      <Select
        label={label}
        hideLabel
        disabled={disabled}
        value={entry.value === null ? '' : String(entry.value)}
        onChange={(e) => onSave(e.target.value === '' ? null : e.target.value)}
        options={entry.nullable || entry.value === null ? [{ value: '', label: 'Not set' }, ...options] : options}
      />
    )
  }
  if (type === 'master_ref') {
    // F-11: the rows of the named master the server offers; a stored row no longer offered stays listed.
    const options = (entry.options ?? []).map((o) => ({
      value: String(o.id),
      label: o.offered ? o.label : `${o.label} (no longer offered)`,
    }))
    return (
      <Select
        label={label}
        hideLabel
        disabled={disabled}
        value={entry.value === null || entry.value === undefined ? '' : String(entry.value)}
        onChange={(e) => onSave(e.target.value === '' ? null : Number(e.target.value))}
        options={[{ value: '', label: 'Not set' }, ...options]}
      />
    )
  }
  if (type === 'list' && entry.choices) {
    const chosen = Array.isArray(entry.value) ? (entry.value as string[]) : []
    return (
      <ChoiceGroup legend={label}>
        {entry.choices.map((c) => (
          <Checkbox
            key={c}
            variant="chip"
            label={humanise(c)}
            checked={chosen.includes(c)}
            disabled={disabled}
            onChange={(e) => onSave(entry.choices!.filter((x) => (x === c ? e.target.checked : chosen.includes(x))))}
          />
        ))}
      </ChoiceGroup>
    )
  }
  if (type === 'list') return <SettingText>{formatValue(entry, entry.value)}</SettingText>
  return <Draft entry={entry} disabled={disabled} error={error} onSave={onSave} />
}

/** Number, time and text: typed, then saved when the field is left or Enter is pressed. */
function Draft({
  entry,
  disabled,
  error,
  onSave,
}: {
  entry: SettingEntry
  disabled: boolean
  error?: string
  onSave: SaveValue
}) {
  const shown = entry.value === null || entry.value === undefined ? '' : String(entry.value)
  const [draft, setDraft] = useState(shown)
  const [local, setLocal] = useState<string | null>(null)
  const sent = useRef<string | null>(null) // Enter, then leaving the field, saves once
  // A refused save (409, 422) forgets what was sent, so the same value can be saved again.
  const failed = () => {
    sent.current = null
  }

  const commit = () => {
    if (draft === shown || draft === sent.current) return
    sent.current = draft
    const text = entry.type === 'text' ? draft : draft.trim()
    if (text === '') {
      if (entry.nullable) onSave(null, failed)
      else setLocal('A value is required.')
      return
    }
    setLocal(null)
    if (entry.type === 'int') onSave(Number(text), failed)
    else onSave(text, failed) // decimals as text (no rounding on the way), times as HH:MM, texts as typed
  }
  const common = {
    label: entry.label,
    hideLabel: true,
    disabled,
    value: draft,
    error: local ?? error,
    onBlur: commit,
  }
  if (entry.type === 'text') {
    return <TextArea {...common} rows={2} onChange={(e) => setDraft(e.target.value)} />
  }
  return (
    <TextField
      {...common}
      type={entry.type === 'time' ? 'time' : 'number'}
      inputMode={entry.type === 'int' ? 'numeric' : entry.type === 'decimal' ? 'decimal' : undefined}
      step={entry.type === 'decimal' ? 'any' : undefined}
      min={typeof entry.minimum === 'number' || typeof entry.minimum === 'string' ? entry.minimum : undefined}
      max={typeof entry.maximum === 'number' || typeof entry.maximum === 'string' ? entry.maximum : undefined}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault()
          commit()
        }
      }}
    />
  )
}
