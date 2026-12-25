import { expect, test } from 'vitest'
import { money, plus, roughly } from './money.model.ts'

test.each([
  ['20', '$20.00'],
  ['0.000014000', '$0.000014'],
  ['-5.5', '-$5.50'],
  ['123456789012345678.123456789', '$123,456,789,012,345,678.123456789'],
])('shows %s with every digit', (amount, shown) => {
  expect(money(amount, 'usd')).toBe(shown)
})

test.each([
  ['1234.567891234', '$1,234.57'],
  ['0.000918273', '$0.000918'],
  ['0', '$0.00'],
  ['-0.5', '-$0.50'],
  ['12', '$12.00'],
])('shows %s at a glance', (amount, shown) => {
  expect(roughly(amount, 'usd')).toBe(shown)
})

test.each([
  ['0.1', '0.2', '0.300000000'],
  ['5', '-5.000000001', '-0.000000001'],
  ['-1.5', '-2', '-3.500000000'],
  ['999999999999999999', '0.000000001', '999999999999999999.000000001'],
  ['4.999999999', '0.000000001', '5.000000000'],
])('%s plus %s is exact', (one, other, total) => {
  expect(plus(one, other)).toBe(total)
})
