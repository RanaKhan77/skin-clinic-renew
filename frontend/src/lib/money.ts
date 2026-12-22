// Amounts are exact decimal strings from the server and from the keyboard. They are read as whole paise
// (a bigint) when they must be added or compared, and never as floating-point numbers (inv#10).

const AMOUNT = /^(-?)(\d+)(?:\.(\d*))?$/

/** An amount as rupees with Indian digit grouping and two decimals, from a decimal string. */
export function formatMoney(value: string): string {
  const m = AMOUNT.exec(value.trim())
  if (!m) return value
  const [, sign = '', whole = '0', fraction = ''] = m
  const digits = whole.replace(/^0+(?=\d)/, '')
  const last3 = digits.slice(-3)
  const rest = digits.slice(0, -3)
  const grouped = rest ? `${rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',')},${last3}` : last3
  return `${sign}₹${grouped}.${fraction.padEnd(2, '0').slice(0, 2)}`
}

/** The same amount for a screen or a print: "₹ 2,500.50" with a no-break space so the sign never parts from its digits,
 *  "-₹ 0.50" for a negative one, a dash for nothing, and text that is not an amount as sent. */
export function rupees(value: string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  return AMOUNT.test(value.trim()) ? formatMoney(value).replace('₹', '₹\u00a0') : value
}

/** A non-negative amount with at most two decimals in paise, or null when the text is not one. */
export function toPaise(value: string): bigint | null {
  const m = /^(\d+)(?:\.(\d{0,2}))?$/.exec(value.trim())
  if (!m) return null
  return BigInt(m[1]!) * 100n + BigInt((m[2] ?? '').padEnd(2, '0') || '0')
}

/** Whole paise as a decimal string with two decimals. */
export function fromPaise(paise: bigint): string {
  const negative = paise < 0n
  const abs = negative ? -paise : paise
  const text = `${abs / 100n}.${String(abs % 100n).padStart(2, '0')}`
  return negative ? `-${text}` : text
}

/** Fills amounts oldest first: each gets the smaller of what is left of ``total`` and what is outstanding;
 *  an invoice that gets nothing is left empty. */
export function settleOldestFirst(total: string, outstanding: string[]): string[] {
  let left = toPaise(total) ?? 0n
  return outstanding.map((o) => {
    const owed = toPaise(o) ?? 0n
    const take = left < owed ? left : owed
    left -= take
    return take > 0n ? fromPaise(take) : ''
  })
}
