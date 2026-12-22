import { formatDate, formatTime } from '../../../lib/format'
import { plainNumber } from '../../masters/mastersApi'
import type { PrintPatient, Stamp, TaxRow } from './printsApi'

// How the print pages word what the server sent (display only; no amount is worked out here).

export const patientName = (p: PrintPatient) => [p.title, p.full_name].filter(Boolean).join(' ')
export const ageAndSex = (p: PrintPatient) => [p.age === null ? null : `${p.age} years`, p.gender].filter(Boolean).join(' · ')
/** "medical" as "Medical", "hair_care" as "Hair care": the clinical type of a treatment line as a label. */
export function clinicalTypeLabel(code: string | null): string {
  if (!code) return ''
  const text = code.replace(/_/g, ' ').trim()
  return text.charAt(0).toUpperCase() + text.slice(1)
}
export const percent = (value: string) => `${plainNumber(value)}%`

/** "Name · 21 Dec 2026 · 10:30 am" for a who-and-when of the footer; empty when there is none. */
export function stampText(stamp: Stamp | undefined): string {
  if (!stamp) return ''
  const when = [stamp.date ? formatDate(stamp.date) : null, stamp.time ? formatTime(stamp.time) : null].filter(Boolean).join(' ')
  return [stamp.name, when].filter(Boolean).join(' · ')
}

/** "Cess (2%, 5%)" from the percentages the server stored on the tax rows; plain "Cess" without one. */
export function cessLabel(rows: TaxRow[]): string {
  const found = [...new Set(rows.map((r) => r.cess_pct).filter((v): v is string => v !== null))]
  return found.length > 0 ? `Cess (${found.map(percent).join(', ')})` : 'Cess'
}

export const taxRowKey = (row: TaxRow) => `${row.cgst_pct}-${row.sgst_pct}-${row.cess_pct ?? 0}`

export const STATUS_TEXT: Record<string, string> = { unpaid: 'Unpaid', part_paid: 'Part paid', paid: 'Paid', cancelled: 'Cancelled' }
