import { expect, test } from 'vitest'
import { dayOf, endOf, moment } from './time.model.ts'

// The test browser is in New York.
test('a time is shown where the reader is', () => {
  const { iso, text } = moment(1_798_000_000.25)
  expect(iso).toBe('2026-12-23T04:26:40.250Z')
  expect(text.replace(/\s/g, ' ')).toBe('Dec 22, 2026, 11:26 PM')
})

test('today is the day where the reader is', () => {
  expect(dayOf(Date.parse('2026-02-03T04:00:00Z') / 1000)).toBe('2026-02-02')
})

test('a day ends at midnight where the reader is, also when the clocks change', () => {
  expect(new Date(endOf('2026-12-31') * 1000).toISOString()).toBe('2027-01-01T05:00:00.000Z')
  expect(new Date(endOf('2026-11-01') * 1000).toISOString()).toBe('2026-11-02T05:00:00.000Z')
})
