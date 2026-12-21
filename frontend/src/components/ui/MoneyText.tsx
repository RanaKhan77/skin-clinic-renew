import { formatMoney } from '../../lib/money'

/** An amount in rupees with two decimals, from a decimal string (never a floating-point number). A missing
 *  amount reads as a dash. */
export function MoneyText({ value }: { value: string | null | undefined }) {
  if (value === null || value === undefined || value === '') return <span className="text-faint">—</span>
  return <span className="whitespace-nowrap tabular-nums">{formatMoney(value)}</span>
}
