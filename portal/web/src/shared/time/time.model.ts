import type { Moment } from './time.types.ts'

/** The gateway gives times in seconds since 1970. */
export function moment(seconds: number): Moment {
  const date = new Date(seconds * 1000)
  const format = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  return { iso: date.toISOString(), text: format.format(date) }
}

/** Midnight, for the reader, at the start of a number of days that ends with today. */
export function startOf(days: number, now: number): number {
  const date = new Date(now * 1000)
  date.setHours(0, 0, 0, 0)
  date.setDate(date.getDate() - days + 1)
  return date.getTime() / 1000
}

/** The day that a stretch of 24 hours mostly covers. Its start is an hour off once the clocks change. */
export function dayAt(start: number): Moment {
  const noon = start + 12 * 3600
  const format = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
  return { iso: dayOf(noon), text: format.format(new Date(noon * 1000)) }
}

/** The day it is for the reader, as a date field writes it. */
export function dayOf(seconds: number): string {
  const date = new Date(seconds * 1000)
  const parts = [date.getFullYear(), date.getMonth() + 1, date.getDate()]
  return parts.map((part) => String(part).padStart(2, '0')).join('-')
}

/** When a day from a date field is over, for the reader. */
export function endOf(day: string): number {
  const date = new Date(`${day}T00:00:00`)
  date.setDate(date.getDate() + 1)
  return date.getTime() / 1000
}
