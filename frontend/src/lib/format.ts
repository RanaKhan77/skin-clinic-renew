/** Initials for an avatar: first and last word, ignoring a title such as Dr. */
export function initials(name: string): string {
  const parts = name
    .replace(/^(dr\.?|mr\.?|ms\.?|mrs\.?)\s+/i, '')
    .trim()
    .split(/\s+/)
  const first = parts[0]?.[0] ?? ''
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? '') : ''
  return (first + last).toUpperCase()
}

const DATE_TIME = new Intl.DateTimeFormat('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })

/** A stored time (UTC, ISO text) in the browser's local time, e.g. "16 Dec 2026, 10:00 am". */
export function formatDateTime(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : DATE_TIME.format(d)
}

const DATE = new Intl.DateTimeFormat('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })

/** A date, or a stored time, as a day without a time, e.g. "16 Dec 2026". A date without a time
 *  ("2026-12-16") is read as that calendar day, whatever the browser's time zone. */
export function formatDate(iso: string): string {
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T12:00:00`) : new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : DATE.format(d)
}

const TIME = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit' })

/** The time of day of a stored time, in the browser's local time, e.g. "10:30 am". A wall-clock time
 *  without a date ("22:15", as the server gives it in the branch's zone) is shown as that time,
 *  whatever the browser's time zone. */
export function formatTime(iso: string): string {
  const d = /^\d{2}:\d{2}$/.test(iso) ? new Date(`2000-01-01T${iso}:00`) : new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : TIME.format(d)
}
