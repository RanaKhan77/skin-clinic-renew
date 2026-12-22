import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { Button } from '../../../components/ui/Button'
import { Note, PageHeader } from '../../../components/ui/Misc'
import type { PrintPurpose } from '../../../components/ui/PrintActions'
import { ErrorState, LoadingState } from '../../../components/ui/States'
import { ConsolidatedBillPrint } from './ConsolidatedBillPrint'
import { ConsultationBillPrint } from './ConsultationBillPrint'
import { DayClosePrint } from './DayClosePrint'
import { ProcedureBillPrint } from './ProcedureBillPrint'
import { ReceiptPrint } from './ReceiptPrint'
import { RefundNotePrint } from './RefundNotePrint'
import {
  errorText,
  openingKey,
  printPath,
  recordPrint,
  takeHanded,
  type BillPrint,
  type ConsolidatedPrint,
  type DayClosePrint as DayCloseData,
  type PrintData,
  type PrintKind,
  type ReceiptPrint as ReceiptData,
  type RefundNotePrint as RefundData,
} from './printsApi'

// The print page of a bill (PRD #95 req. 18; REQ-PRT-002 to REQ-PRT-008): /reception/billing/print/:kind/:id.
// Opening the page is a copy. Print or Download on a screen records it and hands it over for this one opening;
// a page opened any other way (a reload, a link, Back and Forward) records a copy of its own, and so does the
// page's own Print button, so every later copy shows DUPLICATE before it is printed. The page asks the browser
// to print once per copy, after the clinic logo has loaded or failed. A download is the browser's Save as PDF
// until the server PDF engine is chosen after phase 2.

/** The page of each kind of print. */
const VIEWS: Record<string, (data: PrintData, onLogoSettled: () => void) => ReactNode> = {
  consultation_bill: (d, s) => <ConsultationBillPrint data={d as BillPrint} onLogoSettled={s} />,
  procedure_bill: (d, s) => <ProcedureBillPrint data={d as BillPrint} onLogoSettled={s} />,
  consolidated_bill: (d, s) => <ConsolidatedBillPrint data={d as ConsolidatedPrint} onLogoSettled={s} />,
  receipt: (d, s) => <ReceiptPrint data={d as ReceiptData} onLogoSettled={s} />,
  refund_note: (d, s) => <RefundNotePrint data={d as RefundData} onLogoSettled={s} />,
  day_close: (d, s) => <DayClosePrint data={d as DayCloseData} onLogoSettled={s} />,
}

const NAMES: Record<string, string> = {
  consultation_bill: 'Consultation bill',
  procedure_bill: 'Procedure bill',
  consolidated_bill: 'Consolidated bill',
  receipt: 'Payment receipt',
  refund_note: 'Refund note',
  day_close: 'Day close',
}

export function PrintPage() {
  const { kind = '', id: rawId = '' } = useParams()
  const id = Number(rawId)
  const [query] = useSearchParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const requested = query.get('copy')
  const copy = requested !== null && /^\d+$/.test(requested) ? Number(requested) : null
  const purpose: PrintPurpose = query.get('purpose') === 'download' ? 'download' : 'print'
  const supported = kind in VIEWS && Number.isInteger(id) && id > 0
  // One opening: the handed-over copy, else a new one. Never kept after the page is left (gcTime 0), so
  // Back and Forward, or coming back later, is a new opening.
  const found = useQuery({
    queryKey: openingKey(kind, id),
    queryFn: async () => takeHanded(kind, id) ?? recordPrint(kind as PrintKind, id, purpose),
    enabled: supported,
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchOnMount: false,
  })
  const data = found.data
  const [settledLogo, setSettledLogo] = useState<string | null>(null)
  const [again, setAgain] = useState(false)
  const [againError, setAgainError] = useState<string | null>(null)
  const printedFor = useRef<PrintData | null>(null)
  const ready = data !== undefined && (!data.header.logo_url || settledLogo === data.header.logo_url)

  // The address shows the number of the copy on screen (the cache key does not hold it, so this fetches nothing).
  useEffect(() => {
    if (data && data.copy_number !== copy) void navigate(printPath(kind, id, data.copy_number, purpose), { replace: true })
  }, [data, copy, kind, id, purpose, navigate])
  // The browser's print dialog opens once per copy, after the logo has loaded or failed.
  useEffect(() => {
    if (data && ready && printedFor.current !== data) {
      printedFor.current = data
      window.print()
    }
  }, [data, ready])

  const printAgain = async () => {
    if (again) return
    setAgain(true)
    setAgainError(null)
    try {
      client.setQueryData(openingKey(kind, id), await recordPrint(kind as PrintKind, id, 'print'))
    } catch (err) {
      setAgainError(errorText(err))
    } finally {
      setAgain(false)
    }
  }

  if (!supported) return <ErrorState title="This print is not available" message="Choose Print or Download on the document again." />
  if (found.isError) return <ErrorState title="The print could not be made" message={errorText(found.error)} onRetry={() => void found.refetch()} />
  if (found.isPending || !data) return <LoadingState label="Preparing the print…" />
  const view = VIEWS[kind]!
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title={NAMES[kind] ?? 'Print'}
        description={data.copy_number > 1 ? `Copy ${data.copy_number} (duplicate)` : undefined}
        actions={
          <>
            <Button onClick={() => void navigate(-1)}>Back</Button>
            <Button variant="primary" icon="file" busy={again} onClick={() => void printAgain()}>
              Print
            </Button>
          </>
        }
      />
      {purpose === 'download' ? <Note tone="info">To save a PDF, choose Save as PDF as the printer in the print window.</Note> : null}
      {againError ? <Note tone="error">{againError}</Note> : null}
      {view(data, () => setSettledLogo(data.header.logo_url))}
    </div>
  )
}
