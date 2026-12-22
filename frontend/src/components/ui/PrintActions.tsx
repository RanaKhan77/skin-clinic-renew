import { Button } from './Button'

export type PrintPurpose = 'print' | 'download'

/**
 * Print and Download for a bill, receipt or day close. Each click records one copy on the server and opens the
 * print page (the caller does both in ``onPrint``); a download is the browser's Save as PDF on that page, until the
 * server PDF engine is chosen. ``busy`` names the purpose in progress and blocks a second click (TR-FE-06).
 */
export function PrintActions({
  onPrint,
  busy = null,
  disabled = false,
  label = 'document',
}: {
  onPrint: (purpose: PrintPurpose) => void
  busy?: PrintPurpose | null
  disabled?: boolean
  /** What is printed, for screen readers ("bill", "receipt"). */
  label?: string
}) {
  return (
    <fieldset aria-label={`Print the ${label}`} className="m-0 flex min-w-0 flex-wrap items-center gap-2 border-0 p-0">
      <Button icon="file" disabled={disabled || busy !== null} busy={busy === 'print'} onClick={() => onPrint('print')}>
        Print
      </Button>
      <Button disabled={disabled || busy !== null} busy={busy === 'download'} onClick={() => onPrint('download')}>
        Download
      </Button>
    </fieldset>
  )
}
