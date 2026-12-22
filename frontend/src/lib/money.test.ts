import { describe, expect, it } from 'vitest'
import { formatMoney, fromPaise, rupees, settleOldestFirst, toPaise } from './money'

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

// Verify repair R6a: the one formatter for screens and prints: rupee sign, no-break space, Indian grouping.
describe('rupees', () => {
  it('joins the sign and the digits with a no-break space, from the text', () => {
    expect(rupees('2500.5')).toBe('₹\u00a02,500.50')
    expect(rupees('-0.50')).toBe('-₹\u00a00.50')
    expect(rupees('99999999999999.99')).toBe('₹\u00a09,99,99,99,99,99,999.99')
    expect(rupees('9007199254740993.01')).toBe('₹\u00a09,00,71,99,25,47,40,993.01')
  })
  it('shows a dash for nothing and other text as sent', () => {
    expect(rupees(null)).toBe('—')
    expect(rupees('')).toBe('—')
    expect(rupees('n/a')).toBe('n/a')
  })
})
