import { expect, it } from 'vitest'
import { amountText, formatMoney, formatPrice, formatRound, monthName, readAmount } from './money'

it('writes amounts as the server does', () => {
  expect([1_234_500_000, 4_999, 5_000, -5_000_000, -4_999, 0].map((x) => formatMoney(x, 'EUR'))).toEqual(['€1,234.50', '€0.00', '€0.01', '-€5.00', '€0.00', '€0.00'])
  expect(formatMoney(1_000_000, 'CHF')).toBe('CHF 1.00')
  expect([900_000_000, 12_500_000].map((x) => formatRound(x, 'USD'))).toEqual(['$900', '$12.50'])
  expect([75_000, 3_000_000].map((x) => formatPrice(x, 'GBP'))).toEqual(['£0.075', '£3.00'])
})

it('reads amounts that people enter', () => {
  expect(['', ' ', '12.5', '0,1', '1.005', 'x', '-5'].map(readAmount)).toEqual([null, null, 12_500_000, 100_000, 1_005_000, undefined, -5_000_000])
  expect([null, 12_500_000].map(amountText)).toEqual(['', '12.5'])
})

it('names a month', () => {
  expect([monthName('2027-01-01'), monthName('2027-01-01', false)]).toEqual(['January 2027', 'January'])
})
