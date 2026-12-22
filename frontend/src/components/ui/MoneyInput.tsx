import { forwardRef } from 'react'
import { TextField, type TextFieldProps } from './TextField'

const SHAPE = /^\d{0,10}(\.\d{0,2})?$/

/** Characters an amount may hold, kept in order: digits, and the first point with at most two places after it. */
function clean(text: string): string {
  const kept = text.replace(/[^\d.]/g, '')
  const at = kept.indexOf('.')
  const joined = at === -1 ? kept : `${kept.slice(0, at + 1)}${kept.slice(at + 1).replaceAll('.', '')}`
  let out = joined
  while (!SHAPE.test(out) && out.length > 0) out = out.slice(0, -1)
  return out
}

export type MoneyInputProps = Omit<TextFieldProps, 'value' | 'onChange' | 'type'> & {
  /** The amount as a decimal string ("1500", "1500.50"); empty while nothing is typed. */
  value: string
  onChange: (value: string) => void
}

/** An amount field that keeps the decimal string: it accepts digits and one point with at most two places, and
 *  hands the screen text, never a number (inv#10). */
export const MoneyInput = forwardRef<HTMLInputElement, MoneyInputProps>(function MoneyInput({ value, onChange, ...rest }, ref) {
  return (
    <TextField
      ref={ref}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      value={value}
      onChange={(e) => onChange(clean(e.target.value))}
      {...rest}
    />
  )
})
