import type { ReactNode } from 'react'
import { Button } from './Button'
import { TextArea } from './TextField'

/**
 * A typed clinical notes field with versions (PRD #78 req. 11; BR-VOI-019 to 022): the text area, the saved
 * version's number with the reviewed mark, and the actions. The draft lives in the browser only: it is saved by
 * Save note and never replaces the saved value by itself (AC-VOI-01); Discard change goes back to the saved
 * value; Mark reviewed marks the current saved version. ``toolbar`` is the place where the microphone button
 * goes with the voice pilot.
 */
export function NoteField({
  label,
  value,
  onChange,
  savedNumber,
  reviewed,
  dirty,
  onSave,
  onDiscard,
  onReview,
  versionCount = 0,
  onShowVersions,
  busy = false,
  error,
  disabled = false,
  toolbar,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  /** The saved version's number; 0 when nothing is saved yet. */
  savedNumber: number
  reviewed: boolean
  /** The text differs from the saved value. */
  dirty: boolean
  onSave: () => void
  onDiscard?: () => void
  onReview: () => void
  /** How many earlier versions there are. */
  versionCount?: number
  onShowVersions?: () => void
  busy?: boolean
  error?: string
  disabled?: boolean
  toolbar?: ReactNode
}) {
  const status = dirty ? 'Unsaved change' : savedNumber === 0 ? 'Not saved yet' : `Version ${savedNumber}${reviewed ? ' · Reviewed' : ''}`
  return (
    <fieldset aria-label={`${label} note`} className="m-0 flex min-w-0 flex-col gap-1.5 border-0 p-0">
      <TextArea label={label} rows={3} value={value} disabled={disabled} error={error} onChange={(e) => onChange(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12.5px] text-muted">{status}</span>
        {toolbar}
        <span className="flex-1" />
        {versionCount > 0 && onShowVersions ? (
          <Button size="sm" variant="ghost" onClick={onShowVersions}>
            {versionCount === 1 ? '1 earlier version' : `${versionCount} earlier versions`}
          </Button>
        ) : null}
        {!disabled && dirty ? (
          <>
            {onDiscard ? (
              <Button size="sm" onClick={onDiscard}>
                Discard change
              </Button>
            ) : null}
            <Button size="sm" variant="primary" busy={busy} onClick={onSave}>
              Save note
            </Button>
          </>
        ) : null}
        {!disabled && !dirty && savedNumber > 0 && !reviewed ? (
          <Button size="sm" busy={busy} onClick={onReview}>
            Mark reviewed
          </Button>
        ) : null}
      </div>
    </fieldset>
  )
}
