import type { ReactNode } from 'react'
import { Button } from '../../components/ui/Button'
import { Note } from '../../components/ui/Misc'
import { REASON_LABEL, refOf, type DuplicateRow, type PatientRef } from './receptionApi'

/**
 * The possible duplicates of a patient being saved (BR-REG-006): who they are and why they were
 * listed. The server decides what is a possible duplicate; the person at the desk chooses an
 * existing patient or confirms that the patient is new. ``children`` holds the confirm button.
 */
export function DuplicateList({
  items,
  onDetails,
  onVisit,
  children,
}: {
  items: DuplicateRow[]
  onDetails?: (patient: PatientRef) => void
  onVisit?: (patient: PatientRef) => void
  children?: ReactNode
}) {
  if (items.length === 0) return null
  return (
    <Note label="Possible duplicates">
        <b>{items.length > 1 ? 'Possible duplicates' : 'Possible duplicate'}. Check before saving.</b>
        <ul className="my-1.5 flex list-none flex-col gap-2 p-0">
          {items.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span>
                {p.full_name} · {p.patient_number}
                {p.mobile ? ` · ${p.mobile}` : ''} ({p.reasons.map((r) => REASON_LABEL[r] ?? r).join(', ')})
              </span>
              {onDetails ? (
                <Button size="sm" aria-label={`Details of ${p.full_name}`} onClick={() => onDetails(refOf(p))}>
                  Details
                </Button>
              ) : null}
              {onVisit ? (
                <Button size="sm" aria-label={`New visit for ${p.full_name}`} onClick={() => onVisit(refOf(p))}>
                  New visit for them
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
        {children}
    </Note>
  )
}
