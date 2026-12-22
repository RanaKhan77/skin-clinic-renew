import { Note } from '../../../components/ui/Misc'
import { PrintActions } from '../../../components/ui/PrintActions'
import { usePrintDocument, type PrintKind } from './printsApi'

/** Print and Download of one document, for any billing screen: records the copy and opens the print page. */
export function PrintDocumentActions({ kind, id, label = 'bill' }: { kind: PrintKind; id: number; label?: string }) {
  const { open, busy, error } = usePrintDocument(kind, id)
  return (
    <div className="flex flex-col gap-2">
      <PrintActions label={label} busy={busy} onPrint={(purpose) => void open(purpose)} />
      {error ? <Note tone="error">{error}</Note> : null}
    </div>
  )
}
