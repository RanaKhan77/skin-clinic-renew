// Amounts are decimal strings from the server to the screen (inv#10). Nothing here turns one into a JS number: display
// works on the text, and the few sums a form needs (the payment's allocation) are exact integers of paise.


/** What a money field may hold: digits with at most two decimal places (the server refuses anything else). */
export const isMoneyText = (value: string): boolean => /^\d{1,10}(\.\d{1,2})?$/.test(value)

/** The text as exact paise (an integer); text that is not an amount is zero. */
export function toPaise(value: string): bigint {
  const found = /^(\d+)(?:\.(\d{0,2}))?$/.exec(value.trim())
  if (!found) return 0n
  return BigInt(found[1]!) * 100n + BigInt((found[2] ?? '').padEnd(2, '0'))
}

/** Paise as the amount text with two places. */
export function fromPaise(paise: bigint): string {
  const sign = paise < 0n ? '-' : ''
  const abs = paise < 0n ? -paise : paise
  return `${sign}${abs / 100n}.${String(abs % 100n).padStart(2, '0')}`
}

export const addPaise = (a: bigint, b: bigint): bigint => a + b
export const minPaise = (a: bigint, b: bigint): bigint => (a < b ? a : b)
