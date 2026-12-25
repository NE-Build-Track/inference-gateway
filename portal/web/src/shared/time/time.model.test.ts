import { expect, test } from 'vitest'
import { dayAt, dayOf, endOf, moment, startOf } from './time.model.ts'

// The test browser is in New York.
test('a time is shown where the reader is', () => {
  const { iso, text } = moment(1_798_000_000.25)
  expect(iso).toBe('2026-12-23T04:26:40.250Z')
  expect(text.replace(/\s/g, ' ')).toBe('Dec 22, 2026, 11:26 PM')
})

test('today is the day where the reader is', () => {
  expect(dayOf(Date.parse('2026-02-03T04:00:00Z') / 1000)).toBe('2026-02-02')
})

test('days start at midnight where the reader is, and keep their names when the clocks change', () => {
  const start = startOf(7, Date.parse('2026-11-04T15:00:00Z') / 1000)
  expect(new Date(start * 1000).toISOString()).toBe('2026-10-29T04:00:00.000Z')
  const days = Array.from({ length: 7 }, (_, i) => dayAt(start + i * 86_400))
  expect(days.map((day) => day.iso)).toEqual([
    '2026-10-29',
    '2026-10-30',
    '2026-10-31',
    '2026-11-01',
    '2026-11-02',
    '2026-11-03',
    '2026-11-04',
  ])
  expect(days[3]?.text).toBe('Nov 1, 2026')
})

test('a day ends at midnight where the reader is, also when the clocks change', () => {
  expect(new Date(endOf('2026-12-31') * 1000).toISOString()).toBe('2027-01-01T05:00:00.000Z')
  expect(new Date(endOf('2026-11-01') * 1000).toISOString()).toBe('2026-11-02T05:00:00.000Z')
})
