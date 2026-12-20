import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { Hint } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { formatDateTime } from '../../lib/format'
import { errorText, NOTE_FIELDS, useNoteVersions, type NoteName } from './consultationsApi'

/** Every saved version of a notes field with who and when and the reviewed mark, newest first (REQ-VOI-003). */
export function NoteVersionsDialog({ consultationId, field, onClose }: { consultationId: number; field: NoteName; onClose: () => void }) {
  const versions = useNoteVersions(consultationId, field, true)
  const label = NOTE_FIELDS.find((n) => n.field === field)?.label ?? 'Note'
  return (
    <Dialog title={`${label}: versions`} wide onClose={onClose} footer={<Button onClick={onClose}>Close</Button>}>
      {versions.isPending ? (
        <LoadingState label="Loading the versions…" />
      ) : versions.isError ? (
        <ErrorState message={errorText(versions.error)} onRetry={() => void versions.refetch()} />
      ) : (
        <ol aria-label="Note versions" className="m-0 flex list-none flex-col gap-3 p-0">
          {versions.data.versions.map((v) => (
            <li key={v.number}>
              <b>{`Version ${v.number}`}</b>
              <Hint>{`${v.saved_by_name ?? 'Unknown'} · ${formatDateTime(v.saved_at)}${v.reviewed ? ` · Reviewed${v.reviewed_by_name ? ` by ${v.reviewed_by_name}` : ''}` : ''}`}</Hint>
              <p className="m-0 whitespace-pre-line">{v.text}</p>
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  )
}
