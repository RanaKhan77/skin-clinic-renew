import { describe, expect, it } from 'vitest'
import { formatMoney, fromPaise, settleOldestFirst, toPaise } from './money'

// F-14-T6: amounts are exact decimal strings and are never parsed to floating point.
describe('money helpers', () => {
  it('formats rupees with Indian grouping and two decimals from the string', () => {
    expect(formatMoney('0')).toBe('₹0.00')
    expect(formatMoney('202.5')).toBe('₹202.50')
    expect(formatMoney('1714.00')).toBe('₹1,714.00')
    expect(formatMoney('123456.7')).toBe('₹1,23,456.70')
    expect(formatMoney('12345678.90')).toBe('₹1,23,45,678.90')
    expect(formatMoney('-72.00')).toBe('-₹72.00')
  })

  it('keeps digits a float could not (more than 15 significant digits)', () => {
    expect(formatMoney('9007199254740993.01')).toBe('₹9,00,71,99,25,47,40,993.01')
  })

  it('reads paise exactly and refuses what is not an amount', () => {
    expect(toPaise('202.00')).toBe(20200n)
    expect(toPaise('0.1')).toBe(10n)
    expect(toPaise('300')).toBe(30000n)
    expect(toPaise('')).toBeNull()
    expect(toPaise('abc')).toBeNull()
    expect(toPaise('1.234')).toBeNull()
    expect(toPaise('-5')).toBeNull()
    expect(fromPaise(20200n)).toBe('202.00')
    expect(fromPaise(5n)).toBe('0.05')
  })

  it('settles the oldest invoices first with what is left of the payment', () => {
    expect(settleOldestFirst('500', ['202.00', '642.00'])).toEqual(['202.00', '298.00'])
    expect(settleOldestFirst('100', ['202.00', '642.00'])).toEqual(['100.00', ''])
    expect(settleOldestFirst('1000', ['202.00', '642.00'])).toEqual(['202.00', '642.00'])
    expect(settleOldestFirst('', ['202.00'])).toEqual([''])
    expect(settleOldestFirst('0.30', ['0.10', '0.20', '0.50'])).toEqual(['0.10', '0.20', ''])
  })
})
